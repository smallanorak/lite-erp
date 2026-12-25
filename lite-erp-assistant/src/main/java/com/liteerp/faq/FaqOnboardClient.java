package com.liteerp.faq;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;

/**
 * FAQ Platform「门户」接口客户端：注册/登录控制台账号、探测出口 IP、申请接入凭据。
 *
 * <p>与 {@link FaqClient} 的区别：这里打的是 {@code /api/v1/console/**}，走的是控制台会话 Cookie +
 * CSRF 双提交，不是 appId/secret 签名。会话只在一次「注册接入」请求内使用，用完即弃，
 * 不落库、不跨请求复用——ERP 服务端不该长期保管对端的控制台登录态。</p>
 *
 * <p>换取到的 appId / appSecret 才是长期凭据，由 {@link FaqConfigService} 加密存进
 * {@code sys_faq_config}，之后所有问答走 {@link FaqClient}。</p>
 */
public class FaqOnboardClient {

    private static final Logger log = LoggerFactory.getLogger(FaqOnboardClient.class);

    private static final String SMS_SEND = "/api/v1/console/auth/sms/send";
    private static final String CLIENT_IP = "/api/v1/console/auth/client-ip";
    private static final String REGISTER = "/api/v1/console/auth/register";
    private static final String LOGIN = "/api/v1/console/auth/login";
    private static final String APPS = "/api/v1/console/apps";

    private static final String SESSION_COOKIE = "faq_console_session";
    private static final String CSRF_COOKIE = "faq_console_csrf";
    private static final String CSRF_HEADER = "X-CSRF-Token";

    private final ObjectMapper objectMapper;
    private final HttpClient http;

    public FaqOnboardClient(ObjectMapper objectMapper) {
        this.objectMapper = objectMapper;
        this.http = HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(5))
                .version(HttpClient.Version.HTTP_1_1)
                .build();
    }

    /** 发短信验证码，返回 devCode（平台开了验证码回显时才有值）。 */
    public SmsResult sendSms(String baseUrl, String phone, String scene) {
        ObjectNode body = objectMapper.createObjectNode();
        body.put("phone", phone);
        body.put("scene", scene);
        JsonNode data = call(baseUrl, "POST", SMS_SEND, body.toString(), null);
        return new SmsResult(
                data.path("ttlSeconds").asInt(300),
                text(data, "devCode"),
                data.path("mock").asBoolean(false));
    }

    /** 探测平台看到的出口 IP 与建议 CIDR（用于申请凭据时的 IP 白名单）。 */
    public ClientIp clientIp(String baseUrl) {
        JsonNode data = call(baseUrl, "GET", CLIENT_IP, null, null);
        String ip = text(data, "clientIp");
        String cidr = text(data, "suggestedCidr");
        if (ip == null || ip.isBlank()) {
            throw new OnboardException("IP_PROBE_FAILED", "平台没有返回出口 IP，检查服务地址是否正确");
        }
        return new ClientIp(ip, cidr == null || cidr.isBlank() ? ip : cidr);
    }

    /** 注册并开通租户；成功返回会话票据。 */
    public Session register(String baseUrl, String phone, String smsCode, String password, String tenantName) {
        ObjectNode body = objectMapper.createObjectNode();
        body.put("phone", phone);
        body.put("smsCode", smsCode);
        if (password != null && !password.isBlank()) {
            body.put("password", password);
        }
        if (tenantName != null && !tenantName.isBlank()) {
            body.put("tenantName", tenantName);
        }
        return auth(baseUrl, REGISTER, body);
    }

    /** 用已有账号登录（短信验证码方式）。 */
    public Session login(String baseUrl, String phone, String smsCode) {
        ObjectNode body = objectMapper.createObjectNode();
        body.put("phone", phone);
        body.put("smsCode", smsCode);
        return auth(baseUrl, LOGIN, body);
    }

    /** 列出当前租户下的接入凭据（不含明文 secret）。 */
    public List<AppBrief> listApps(String baseUrl, Session session) {
        JsonNode data = call(baseUrl, "GET", APPS, null, session);
        List<AppBrief> list = new ArrayList<>();
        for (JsonNode item : data) {
            list.add(new AppBrief(text(item, "appId"), text(item, "name"),
                    text(item, "remark"), text(item, "source"), text(item, "ipPolicyMode")));
        }
        return list;
    }

    /**
     * 轮换已有凭据的密钥：用于重复接入，避免每点一次就新建一条、把租户配额耗尽。
     * 明文 secret 只在本次响应出现。
     */
    public IssuedApp rotateApp(String baseUrl, Session session, String appId) {
        JsonNode data = call(baseUrl, "POST", APPS + "/" + appId + "/rotate", "{}", session);
        JsonNode app = data.path("app");
        String secret = text(data, "secret");
        if (secret == null) {
            throw new OnboardException("ROTATE_FAILED", "平台没有返回新密钥，请到门户确认凭据状态");
        }
        return new IssuedApp(appId, secret, text(app, "name"), text(app, "ipPolicyMode"));
    }

    /** 申请接入凭据：服务端生成 appId 与 secret，明文 secret 只在本次响应出现。 */
    public IssuedApp createApp(String baseUrl, Session session, String name, String remark,
                               String cidr, String ipRemark) {
        ObjectNode body = objectMapper.createObjectNode();
        body.put("name", name);
        body.put("remark", remark);
        body.put("ipPolicyMode", "ENFORCE");
        ArrayNode rules = body.putArray("ipRules");
        ObjectNode rule = rules.addObject();
        rule.put("cidr", cidr);
        rule.put("remark", ipRemark);
        rule.put("enabled", true);
        JsonNode data = call(baseUrl, "POST", APPS, body.toString(), session);
        JsonNode app = data.path("app");
        String appId = text(app, "appId");
        String secret = text(data, "secret");
        if (appId == null || secret == null) {
            throw new OnboardException("ISSUE_FAILED", "平台没有返回 appId 或密钥，请到门户确认凭据是否已生成");
        }
        return new IssuedApp(appId, secret, text(app, "name"), text(app, "ipPolicyMode"));
    }

    // ==================== 内部实现 ====================

    private Session auth(String baseUrl, String path, ObjectNode body) {
        JsonNode data = call(baseUrl, "POST", path, body.toString(), null, true);
        // 会话与 CSRF 在 Cookie 里，call 已经解析好并塞进 lastSession
        Session session = LAST_SESSION.get();
        LAST_SESSION.remove();
        if (session == null || session.cookieHeader() == null) {
            throw new OnboardException("NO_SESSION", "平台没有下发会话 Cookie，检查服务地址是否指向门户所在站点");
        }
        return new Session(session.cookieHeader(), session.csrfToken(), text(data, "tenantName"), text(data, "tenantId"));
    }

    /** 一次调用里要顺带把 Set-Cookie 带回来，用 ThreadLocal 传，避免把返回值搞成二元组。 */
    private static final ThreadLocal<Session> LAST_SESSION = new ThreadLocal<>();

    private JsonNode call(String baseUrl, String method, String path, String body, Session session) {
        return call(baseUrl, method, path, body, session, false);
    }

    private JsonNode call(String baseUrl, String method, String path, String body, Session session,
                          boolean captureSession) {
        String base = normalizeBase(baseUrl);
        HttpRequest.Builder builder = HttpRequest.newBuilder(URI.create(base + path))
                .timeout(Duration.ofSeconds(15))
                .header("Accept", "application/json");
        if (session != null) {
            builder.header("Cookie", session.cookieHeader());
            if (session.csrfToken() != null && !session.csrfToken().isBlank()) {
                builder.header(CSRF_HEADER, session.csrfToken());
            }
        }
        if (body != null) {
            builder.header("Content-Type", "application/json; charset=utf-8")
                    .method(method, HttpRequest.BodyPublishers.ofString(body, StandardCharsets.UTF_8));
        } else {
            builder.method(method, HttpRequest.BodyPublishers.noBody());
        }

        HttpResponse<String> response;
        try {
            response = http.send(builder.build(), HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
        } catch (IOException ex) {
            throw new OnboardException("NETWORK", "连不上 FAQ 平台（" + base + "）：" + ex.getMessage());
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
            throw new OnboardException("NETWORK", "请求被中断");
        }

        if (captureSession) {
            LAST_SESSION.set(readSession(response));
        }

        JsonNode root;
        try {
            root = objectMapper.readTree(response.body());
        } catch (IOException ex) {
            throw new OnboardException("BAD_RESPONSE",
                    "平台返回的不是 JSON（HTTP " + response.statusCode() + "），检查服务地址是否少了门户前缀");
        }
        String code = root.path("code").asText("");
        if (!"OK".equalsIgnoreCase(code)) {
            String message = root.path("message").asText("平台返回 " + code);
            throw new OnboardException(code.isBlank() ? "HTTP_" + response.statusCode() : code, message);
        }
        log.debug("[faq-onboard] {} {} -> {}", method, path, response.statusCode());
        return root.path("data");
    }

    private static Session readSession(HttpResponse<String> response) {
        List<String> cookies = new ArrayList<>();
        String csrf = null;
        for (String header : response.headers().allValues("set-cookie")) {
            String pair = header.split(";", 2)[0].trim();
            if (pair.isEmpty()) {
                continue;
            }
            cookies.add(pair);
            if (pair.startsWith(CSRF_COOKIE + "=")) {
                csrf = pair.substring((CSRF_COOKIE + "=").length());
            }
        }
        if (cookies.isEmpty()) {
            return null;
        }
        boolean hasSession = cookies.stream().anyMatch(c -> c.startsWith(SESSION_COOKIE + "="));
        if (!hasSession) {
            return null;
        }
        return new Session(String.join("; ", cookies), csrf, null, null);
    }

    static String normalizeBase(String baseUrl) {
        if (baseUrl == null || baseUrl.isBlank()) {
            throw new OnboardException("PARAM", "请填写 FAQ 平台服务地址");
        }
        String base = baseUrl.trim();
        if (!base.startsWith("http://") && !base.startsWith("https://")) {
            throw new OnboardException("PARAM", "服务地址要以 http:// 或 https:// 开头");
        }
        while (base.endsWith("/")) {
            base = base.substring(0, base.length() - 1);
        }
        return base;
    }

    private static String text(JsonNode node, String field) {
        JsonNode value = node.path(field);
        return value.isMissingNode() || value.isNull() ? null : value.asText();
    }

    /**
     * @param clientIp      平台看到的来源 IP
     * @param suggestedCidr 建议写进白名单的 CIDR
     */
    public record ClientIp(String clientIp, String suggestedCidr) {}

    /**
     * @param cookie      会话与 CSRF 的 Cookie 头拼装结果
     * @param csrfToken   CSRF 令牌，写请求要放进 {@code X-CSRF-Token}
     * @param tenantName  账号所属租户名（注册时为新租户）
     * @param tenantId    租户 ID（仅用于回显）
     */
    public record Session(String cookieHeader, String csrfToken, String tenantName, String tenantId) {}

    /**
     * @param ttlSeconds 验证码有效期
     * @param devCode    回显验证码（平台开启时才有）
     * @param mock       是否走 mock 短信通道
     */
    public record SmsResult(int ttlSeconds, String devCode, boolean mock) {}

    /**
     * @param appId        平台生成的接入标识
     * @param appSecret    一次性返回的签名密钥，调用方必须立即加密落库
     * @param name         应用名
     * @param ipPolicyMode IP 策略模式
     */
    public record IssuedApp(String appId, String appSecret, String name, String ipPolicyMode) {}

    /**
     * @param appId        接入标识
     * @param name         应用名
     * @param remark       备注（本系统创建的凭据带固定标记，用于重复接入时轮换而不是新建）
     * @param source       凭据来源：DB / CONFIG
     * @param ipPolicyMode IP 策略模式
     */
    public record AppBrief(String appId, String name, String remark, String source, String ipPolicyMode) {}

    /** 门户接口调用失败：code 用平台错误码（如 USR1003），message 直接面向管理员。 */
    public static class OnboardException extends RuntimeException {
        private final String code;

        public OnboardException(String code, String message) {
            super(message);
            this.code = code;
        }

        public String code() {
            return code;
        }
    }
}
