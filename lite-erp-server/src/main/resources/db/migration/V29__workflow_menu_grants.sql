-- ============================================================
-- 审批入口对岗位角色补齐（V29）
--
-- 背景：审批中心菜单（menu:workflow）此前只发给 ADMIN / DEPT_MANAGER / STAFF，
-- 采购、销售、仓管、财务、演示访客五类角色都拿不到，登录后侧栏看不到「审批中心」，
-- 已提交的单据也没有任何进度入口。更严重的是默认销售流程第二节点按角色 FINANCE
-- 指定审批人，财务没有 menu:workflow 就进不了审批中心，销售单会一直卡在财务复核。
--
-- 角色模板只对新租户生效，存量库必须在这里显式补，按 (role_id, permission_id) 幂等。
-- ============================================================

insert into sys_role_permission (id, tenant_id, role_id, permission_id, created_at, updated_at, deleted)
select b.base + row_number() over (order by r.tenant_id, r.id, p.id),
       r.tenant_id, r.id, p.id,
       CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 0
from sys_role r
         join sys_permission p on p.tenant_id = r.tenant_id and p.deleted = 0
    cross join (select coalesce(max(id), 0) as base from sys_role_permission) b
where r.deleted = 0
  and (
        (r.code in ('PURCHASER', 'SALES') and p.code in ('menu:workflow', 'wf:submit'))
        or (r.code = 'WAREHOUSE' and p.code = 'menu:workflow')
        or (r.code = 'FINANCE' and p.code in ('menu:workflow', 'wf:approve'))
        or (r.code = 'VIEWER' and p.code = 'menu:workflow')
    )
  and not exists (select 1
                  from sys_role_permission rp
                  where rp.role_id = r.id
                    and rp.permission_id = p.id);
