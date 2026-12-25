package com.liteerp.faq;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * 「注册接入」编排：一次请求里把对端账号注册/登录、出口 IP 探测、凭据申请、落库、连通性测试串完。
 *
 * <p>为什么要连成一串：管理员在设置页看到的只有「手机号 + 验证码 + 租户名」，
 * 中间任何一步失败都要能说清是哪一步（账号已注册、IP 未探测到、凭据条数超限、密钥没落库），
 * 而不是抛一句笼统的失败让运维去猜。</p>
 *
 * <p>成功后 appSecret 只在本次响应里出现一次（掩码回显），明文交给
 * {@link FaqConfigService#save} 加密写库；之后问答走 appId+secret 签名。</p>
 */
public class FaqOnboardService {

    private static final Logger log = LoggerFactory.getLogger(FaqOnboardService.class);

    /** 本系统创建的凭据统一带这个备注，重复接入时按它找回来轮换密钥。 */
    static final String MANAGED_REMARK = "LiteERP 系统设置页自动注册";


    private final FaqOnboardClient onboardClient;
    private final FaqConfigService configService;
    private final FaqClient faqClient;

    public FaqOnboardService(FaqOnboardClient onboardClient, FaqConfigService configService, FaqClient faqClient) {
        this.onboardClient = onboardClient;
        this.configService = configService;
        this.faqClient = faqClient;
    }

    /** 发送验证码；scene 为 REGISTER（注册新账号）或 LOGIN（已有账号）。 */
    public Map<String, Object> sendSms(String baseUrl, String phone, String scene) {
        String normalizedScene = "LOGIN".equalsIgnoreCase(scene) ? "LOGIN" : "REGISTER";
        FaqOnboardClient.SmsResult result = onboardClient.sendSms(baseUrl, phone, normalizedScene);
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("ok", true);
        data.put("scene", normalizedScene);
        data.put("ttlSeconds", result.ttlSeconds());
        data.put("mock", result.mock());
        // 平台开了验证码回显（本地联调）时带回来，生产环境这里恒为空
        data.put("devCode", result.devCode());
        return data;
    }

    /**
     * 注册/登录 → 探测出口 IP → 申请凭据 → 保存配置 → 测试连接。
     *
     * <p>返回体里 {@code ok=false} 表示中途失败，{@code step} 指出停在哪一步，前端据此提示。</p>
     */
    public Map<String, Object> onboard(OnboardCommand command, Long userId) {
        String baseUrl = FaqOnboardClient.normalizeBase(command.baseUrl());
        String scene = "LOGIN".equalsIgnoreCase(command.scene()) ? "LOGIN" : "REGISTER";
        String appName = isBlank(command.appName()) ? "LiteERP 生产对接" : command.appName().trim();
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("step", "session");

        FaqOnboardClient.Session session;
        try {
            session = "LOGIN".equals(scene)
                    ? onboardClient.login(baseUrl, command.phone(), command.smsCode())
                    : onboardClient.register(baseUrl, command.phone(), command.smsCode(),
                            command.password(), command.tenantName());
        } catch (FaqOnboardClient.OnboardException ex) {
            return fail(data, "session", ex);
        }

        data.put("tenantName", session.tenantName());
        data.put("step", "ip");
        FaqOnboardClient.ClientIp clientIp;
        try {
            clientIp = onboardClient.clientIp(baseUrl);
        } catch (FaqOnboardClient.OnboardException ex) {
            return fail(data, "ip", ex);
        }
        data.put("clientIp", clientIp.clientIp());

        data.put("step", "issue");
        FaqOnboardClient.IssuedApp issued;
        try {
            // 重复接入时轮换已有凭据：每点一次就新建会把门户的凭据配额（默认 3 条）耗光
            String existingAppId = findManagedAppId(baseUrl, session);
            if (existingAppId != null) {
                issued = onboardClient.rotateApp(baseUrl, session, existingAppId);
                data.put("rotated", true);
            } else {
                issued = onboardClient.createApp(baseUrl, session, appName, MANAGED_REMARK,
                        clientIp.suggestedCidr(), "LiteERP 服务器出口");
                data.put("rotated", false);
            }
        } catch (FaqOnboardClient.OnboardException ex) {
            return fail(data, "issue", ex);
        }

        data.put("step", "save");
        FaqConfigView current = configService.view();
        FaqConfigCommand saveCommand = new FaqConfigCommand(
                true,
                baseUrl,
                issued.appId(),
                issued.appSecret(),
                current.title(),
                current.greeting(),
                current.timeoutMs(),
                current.maxAttempts(),
                current.cacheTtlSeconds(),
                current.rateLimitPerMinute(),
                current.localPhraseEnabled(),
                current.degradeReply());
        FaqConfigView saved = configService.save(saveCommand, userId);

        data.put("step", "test");
        boolean testOk;
        String testMessage;
        try {
            long costMs = faqClient.ping(configService.effective());
            testOk = true;
            testMessage = "连接正常，耗时 " + costMs + " ms";
            configService.recordTestResult(true, testMessage);
        } catch (FaqClient.FaqException ex) {
            testOk = false;
            testMessage = ex.code() + " " + ex.getMessage();
            configService.recordTestResult(false, testMessage);
        }

        data.put("ok", true);
        data.put("step", "done");
        data.put("appId", issued.appId());
        data.put("appSecretMasked", saved.appSecretMasked());
        data.put("ipPolicyMode", issued.ipPolicyMode());
        data.put("testOk", testOk);
        data.put("testMessage", testMessage);
        log.info("[faq] 接入注册完成 tenant={} appId={} ip={} testOk={}",
                session.tenantId(), issued.appId(), clientIp.clientIp(), testOk);
        return data;
    }

    /** 找出本系统此前创建、可以轮换的凭据；找不到返回 null 表示需要新建。 */
    private String findManagedAppId(String baseUrl, FaqOnboardClient.Session session) {
        try {
            for (FaqOnboardClient.AppBrief app : onboardClient.listApps(baseUrl, session)) {
                if (MANAGED_REMARK.equals(app.remark()) && "DB".equalsIgnoreCase(app.source())) {
                    return app.appId();
                }
            }
            return null;
        } catch (FaqOnboardClient.OnboardException ex) {
            // 列不出来就直接新建，失败信息留给后续步骤暴露
            log.warn("[faq] 读取凭据列表失败，按新建处理：{} {}", ex.code(), ex.getMessage());
            return null;
        }
    }

    private static Map<String, Object> fail(Map<String, Object> data, String step, FaqOnboardClient.OnboardException ex) {        data.put("ok", false);
        data.put("step", step);
        data.put("code", ex.code());
        data.put("message", ex.getMessage());
        return data;
    }

    private static boolean isBlank(String value) {
        return value == null || value.isBlank();
    }

    /**
     * @param baseUrl    FAQ 平台服务地址，如 https://www.nohub.site/faq
     * @param phone      控制台账号手机号
     * @param smsCode    短信验证码
     * @param scene      REGISTER 注册新账号 / LOGIN 使用已有账号
     * @param password   口令，可空（空表示纯验证码账号）
     * @param tenantName 租户名，注册时使用；登录时忽略
     * @param appName    凭据名称，便于在门户列表里区分
     */
    public record OnboardCommand(
            String baseUrl,
            String phone,
            String smsCode,
            String scene,
            String password,
            String tenantName,
            String appName) {}
}
