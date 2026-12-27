package com.liteerp.security;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.liteerp.system.service.TenantProvisionService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.client.TestRestTemplate;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.test.context.ActiveProfiles;

import java.time.LocalDateTime;
import java.util.HashMap;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * 演示访客（VIEWER）只读边界回归。
 *
 * <p>访客账号导航全量可见，后台管理页的列表/详情读取接口应放行浏览；
 * 所有写/管理接口仍按真实权限码返回 403，不能因为菜单放开而一并放行写操作。</p>
 */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
@ActiveProfiles("test")
class DemoViewerGuardTest {

    private static final String PASSWORD = "Viewer@123456";

    @Autowired
    private TestRestTemplate rest;
    @Autowired
    private JdbcTemplate jdbc;
    @Autowired
    private PasswordEncoder encoder;
    @Autowired
    private ObjectMapper mapper;
    @Autowired
    private TenantProvisionService provisionService;

    private String token;
    private String username;

    @BeforeEach
    void setUp() throws Exception {
        String tenantCode = "TV-" + System.nanoTime();
        Long tenantId = provisionService.provision(tenantCode, "演示访客租户", "STANDARD",
                "测试联系人", "13800000000", "tv_admin_" + tenantCode.toLowerCase(), "Test@123456");

        Long roleId = jdbc.queryForObject(
                "select id from sys_role where tenant_id = ? and code = 'VIEWER' and deleted = 0",
                Long.class, tenantId);

        LocalDateTime now = LocalDateTime.now();
        Long userId = nextId("sys_user");
        username = "viewer_" + userId;
        jdbc.update("""
                insert into sys_user(id, tenant_id, username, password, real_name, status, is_admin,
                                     must_change_pwd, created_at, updated_at, deleted)
                values(?,?,?,?,?,?,?,?,?,?,0)
                """,
                userId, tenantId, username, encoder.encode(PASSWORD), "演示访客", 1, 0, 0, now, now);
        jdbc.update("""
                insert into sys_user_role(id, tenant_id, user_id, role_id, created_at, updated_at, deleted)
                values(?,?,?,?,?,?,0)
                """,
                nextId("sys_user_role"), tenantId, userId, roleId, now, now);

        token = login(tenantCode, username, PASSWORD);
        assertThat(token).isNotBlank();
    }

    @Test
    @DisplayName("访客可读后台管理页：用户/角色/部门/员工/流程/客服话术与敏感词")
    void viewerCanReadManagementPages() {
        for (String path : new String[] {
                "/api/system/users",
                "/api/system/users/options",
                "/api/system/roles",
                "/api/system/roles/permissions",
                "/api/system/depts",
                "/api/system/depts/tree",
                "/api/system/employees",
                "/api/workflow/definitions",
                "/api/workflow/definitions/biz-types",
                "/api/cs/admin/sensitive-words",
                "/api/system/faq/config",
                "/api/system/faq/phrases"
        }) {
            ResponseEntity<String> resp = rest.exchange(path, HttpMethod.GET, bearer(), String.class);
            assertThat(resp.getStatusCode()).as("GET %s 应放行访客只读浏览", path).isEqualTo(HttpStatus.OK);
        }
    }

    @Test
    @DisplayName("访客写/管理接口仍被 403 拦截")
    void viewerCannotWrite() {
        forbidden(HttpMethod.POST, "/api/system/faq/phrases", Map.of("title", "x", "keywords", "x", "answer", "x"));
        forbidden(HttpMethod.DELETE, "/api/cs/admin/sensitive-words/1", null);
        forbidden(HttpMethod.PUT, "/api/system/settings", Map.of("company.name", "x"));
        forbidden(HttpMethod.POST, "/api/system/users",
                Map.of("username", "hacker01", "password", "x123456", "realName", "黑客", "roleIds", java.util.List.of()));
        forbidden(HttpMethod.PUT, "/api/system/roles/1/permissions", java.util.List.of(1L));
        forbidden(HttpMethod.POST, "/api/workflow/definitions", Map.of(
                "code", "WF-X", "name", "x", "bizType", "PUR_ORDER",
                "nodes", java.util.List.of(Map.of("name", "节点", "operatorType", "DEPT_MANAGER"))));
    }

    private void forbidden(HttpMethod method, String path, Object body) {
        HttpEntity<?> entity = new HttpEntity<>(body, bearerHeaders());
        ResponseEntity<String> resp = rest.exchange(path, method, entity, String.class);
        assertThat(resp.getStatusCode()).as("%s %s 应拦截访客写操作", method, path)
                .isEqualTo(HttpStatus.FORBIDDEN);
    }

    private HttpEntity<String> bearer() {
        return new HttpEntity<>(bearerHeaders());
    }

    private HttpHeaders bearerHeaders() {
        HttpHeaders headers = new HttpHeaders();
        headers.set(HttpHeaders.AUTHORIZATION, "Bearer " + token);
        headers.setContentType(MediaType.APPLICATION_JSON);
        return headers;
    }

    private String login(String tenantCode, String name, String password) throws Exception {
        Map<String, Object> body = new HashMap<>();
        body.put("username", name);
        body.put("password", password);
        body.put("tenantCode", tenantCode);
        ResponseEntity<String> resp = rest.postForEntity("/api/auth/login",
                new HttpEntity<>(body, jsonHeaders()), String.class);
        JsonNode node = mapper.readTree(resp.getBody());
        return node.path("data").path("token").asText();
    }

    private HttpHeaders jsonHeaders() {
        HttpHeaders headers = new HttpHeaders();
        headers.setContentType(MediaType.APPLICATION_JSON);
        return headers;
    }

    private Long nextId(String table) {
        Long max = jdbc.queryForObject("select coalesce(max(id), 0) from " + table, Long.class);
        return (max == null ? 0L : max) + 1;
    }
}
