package com.liteerp.config;

import com.liteerp.system.service.TenantProvisionService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.core.env.Environment;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.crypto.password.PasswordEncoder;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.atLeast;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * 演示访客账号的创建闸门。
 *
 * <p>固定口令的只读 demo 号只服务于公开演示/本地试用，不能随正式生产部署落地。
 * 这里用纯 Mockito 跑初始化器：prod profile 默认跳过 demo 账号；非 prod 仍创建，
 * 避免把演示账号一起过度加门导致本地试用开箱不可用。</p>
 */
class AdminInitializerTest {

    private JdbcTemplate jdbc;
    private PasswordEncoder passwordEncoder;
    private TenantProvisionService provisionService;
    private Environment environment;
    private AdminInitializer initializer;

    @BeforeEach
    void setUp() {
        jdbc = mock(JdbcTemplate.class);
        passwordEncoder = mock(PasswordEncoder.class);
        provisionService = mock(TenantProvisionService.class);
        environment = mock(Environment.class);
        initializer = new AdminInitializer(jdbc, passwordEncoder, provisionService, environment);
    }

    /** 把首启其它查询分支都 mock 成"已存在/空"，只观察 demo 账号这一路是否被插入。 */
    private void mockExistingBaseline() {
        when(jdbc.queryForObject(anyString(), any(Class.class), any()))
                .thenReturn(1L);
        when(jdbc.queryForList(anyString(), any(Class.class)))
                .thenReturn(List.of());
    }

    @Test
    @DisplayName("prod profile：默认不创建固定口令演示账号")
    void prodSkipsDemoAccount() {
        when(environment.getActiveProfiles()).thenReturn(new String[]{"prod"});
        mockExistingBaseline();

        initializer.run(null);

        ArgumentCaptor<Object[]> argsCaptor = ArgumentCaptor.forClass(Object[].class);
        verify(jdbc, atLeast(0)).update(anyString(), argsCaptor.capture());
        for (Object[] args : argsCaptor.getAllValues()) {
            assertThat(List.of(args)).doesNotContain("demo");
        }
    }

    @Test
    @DisplayName("非 prod：保留演示访客账号，本地试用开箱可用")
    void devStillCreatesDemoAccount() {
        when(environment.getActiveProfiles()).thenReturn(new String[]{"dev"});
        mockExistingBaseline();
        // demo 不存在 → 走到创建分支；VIEWER 角色存在
        when(jdbc.queryForObject(anyString(), any(Class.class), any())).thenReturn(0L);
        when(jdbc.queryForList(anyString(), any(Class.class))).thenReturn(List.of(200L));

        initializer.run(null);

        ArgumentCaptor<Object[]> argsCaptor = ArgumentCaptor.forClass(Object[].class);
        verify(jdbc, atLeast(1)).update(anyString(), argsCaptor.capture());
        boolean demoUserInserted = argsCaptor.getAllValues().stream()
                .anyMatch(args -> List.of(args).contains("demo"));
        assertThat(demoUserInserted).as("dev 环境应插入 demo 演示账号").isTrue();
    }
}
