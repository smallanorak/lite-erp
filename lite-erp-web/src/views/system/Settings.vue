<template>
  <div class="page">
    <div class="card">
      <h3 class="section-title">公司信息（用于单据打印抬头）</h3>
      <el-form label-width="120px" style="max-width: 620px">
        <el-form-item label="公司名称">
          <el-input v-model="form['company.name']" placeholder="打印在单据顶部" />
        </el-form-item>
        <el-form-item label="公司地址">
          <el-input v-model="form['company.address']" />
        </el-form-item>
        <el-form-item label="联系电话">
          <el-input v-model="form['company.phone']" />
        </el-form-item>
        <el-form-item label="打印页脚">
          <el-input v-model="form['print.footer']" placeholder="如：本单据由 LiteERP 生成" />
        </el-form-item>
        <el-form-item label="效期预警天数">
          <el-input-number v-model="form['inventory.expiryWarnDays']" :min="1" :max="365" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :disabled="!can('sys:setting')" :loading="saving" @click="save">
            保存设置
          </el-button>
          <span class="muted" style="margin-left: 12px">改公司名不需要重新发版</span>
        </el-form-item>
      </el-form>
    </div>

    <div class="card" style="margin-top: 16px">
      <h3 class="section-title">数据备份</h3>
      <p class="muted" style="margin-top: 0">
        下载的是一个 zip：里面是 manifest.json（结构版本 + 关键表行数）和库文件。
        恢复请用命令行 <code>python scripts/restore.py</code>——它会在覆盖前检查端口是否被占用。
      </p>
      <el-button :disabled="!isAdmin" :loading="backingUp" @click="downloadBackup">
        下载备份包
      </el-button>
      <span class="muted" style="margin-left: 12px">只有管理员能下载：包里等同整库数据</span>
      <div v-if="isAdmin" class="backup-latest">{{ latestBackupText }}</div>
    </div>

    <div class="card" style="margin-top: 16px">
      <h3 class="section-title">经营日报推送</h3>
      <p class="muted" style="margin-top: 0">
        每天 09:00 把前一天的销售额、毛利、应收与库存余额推到群里。
        企业微信、钉钉、飞书的群机器人都可以直接填 webhook 地址；渠道留「自动识别」即可。
      </p>
      <el-form label-width="120px" style="max-width: 720px">
        <el-form-item label="开启推送">
          <el-switch v-model="form['digest.enabled']" active-value="true" inactive-value="false" />
          <span class="muted" style="margin-left: 12px">关闭时不发，配置保留</span>
        </el-form-item>
        <el-form-item label="推送渠道">
          <el-select v-model="form['digest.channel']" style="width: 180px">
            <el-option label="自动识别" value="auto" />
            <el-option label="企业微信" value="wecom" />
            <el-option label="钉钉" value="dingtalk" />
            <el-option label="飞书" value="feishu" />
            <el-option label="通用 JSON" value="generic" />
          </el-select>
        </el-form-item>
        <el-form-item label="Webhook 地址">
          <el-input
            v-model="form['digest.webhook']"
            placeholder="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=..."
          />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :disabled="!can('sys:setting')" :loading="saving" @click="save">
            保存设置
          </el-button>
          <el-button :disabled="!can('sys:setting')" :loading="previewing" @click="previewDigest">
            预览
          </el-button>
          <el-button :disabled="!can('sys:setting')" :loading="testing" @click="sendDigestTest">
            发送测试
          </el-button>
        </el-form-item>
      </el-form>
    </div>

    <div class="card" style="margin-top: 16px">
      <h3 class="section-title">已加载插件</h3>
      <el-table :data="plugins" border size="small" empty-text="未加载任何插件（核心功能不依赖插件）">
        <el-table-column prop="name" label="插件" min-width="220" />
        <el-table-column prop="order" label="执行顺序" width="110" align="center" />
        <el-table-column label="状态" width="100" align="center">
          <template #default="{ row }">
            <el-tag size="small" :type="row.enabled ? 'success' : 'info'">
              {{ row.enabled ? '启用' : '停用' }}
            </el-tag>
          </template>
        </el-table-column>
      </el-table>
      <p class="muted" style="margin-top: 10px">
        扩展方式：实现 <code>ErpPlugin</code> 并声明为 Spring Bean，就能在单据确认/红冲后收到事件，
        不需要改主流程代码。
      </p>
    </div>

    <div class="card" style="margin-top: 16px">
      <h3 class="section-title">智能助手接入</h3>
      <p class="muted" style="margin-top: 0">
        用 FAQ 平台账号完成「注册 / 登录 → 申请凭据 → 写入本系统」，凭据加密入库，保存后即时生效。
        常用对话与敏感词在 <a href="#/system/cs">智能客服</a> 页维护。
      </p>

      <el-form :model="onboard" label-width="96px" :disabled="!can('sys:setting')">
        <el-form-item label="平台地址">
          <el-input v-model="onboard.baseUrl" placeholder="https://www.nohub.site/faq" />
        </el-form-item>
        <el-form-item label="接入方式">
          <el-radio-group v-model="onboard.scene">
            <el-radio-button value="REGISTER">注册新账号</el-radio-button>
            <el-radio-button value="LOGIN">已有账号</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="手机号">
          <el-input v-model="onboard.phone" maxlength="11" placeholder="控制台账号手机号" style="max-width: 240px" />
        </el-form-item>
        <el-form-item v-if="onboard.scene === 'REGISTER'" label="租户名">
          <el-input v-model="onboard.tenantName" maxlength="64" placeholder="开通的租户名称，如 LiteERP 生产" />
        </el-form-item>
        <el-form-item label="凭据名称">
          <el-input v-model="onboard.appName" maxlength="64" placeholder="门户列表里用来区分，如 LiteERP 生产对接" />
        </el-form-item>
        <el-form-item label="验证码">
          <div class="code-row">
            <el-input v-model="onboard.smsCode" maxlength="6" placeholder="短信验证码" style="max-width: 160px" />
            <el-button :loading="smsSending" @click="sendOnboardSms">发送验证码</el-button>
            <span v-if="devCode" class="muted">联调验证码：{{ devCode }}</span>
          </div>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="onboarding" @click="submitOnboard">注册并接入</el-button>
          <span class="muted" style="margin-left: 12px">密钥只在本次响应出现，后端加密保存，页面不再回显明文</span>
        </el-form-item>
      </el-form>

      <el-alert
        v-if="onboardResult"
        :type="onboardResult.ok ? (onboardResult.testOk ? 'success' : 'warning') : 'error'"
        :closable="false"
        show-icon
        :title="onboardResultTitle"
      >
        <div v-if="onboardResult.ok" class="onboard-result">
          <div>租户：{{ onboardResult.tenantName || '—' }}</div>
          <div>appId：{{ onboardResult.appId }}</div>
          <div>密钥：{{ onboardResult.appSecretMasked }}（已加密入库）</div>
          <div>出口 IP：{{ onboardResult.clientIp }}</div>
          <div>连通性：{{ onboardResult.testMessage }}</div>
        </div>
        <div v-else>{{ onboardResult.message }}</div>
      </el-alert>
    </div>

    <el-dialog v-model="digestVisible" title="经营日报预览" width="640px">
      <pre class="digest-preview">{{ digestText }}</pre>
      <template #footer>
        <el-button @click="digestVisible = false">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref, computed } from 'vue'
import { ElMessage } from 'element-plus'
import { settingApi, systemApi, faqApi } from '../../api'
import { useUserStore } from '../../stores/user'

const userStore = useUserStore()
const can = (code) => userStore.can(code)
const isAdmin = computed(() => userStore.user?.admin === true)

const form = reactive({})
const plugins = ref([])
const saving = ref(false)
const backingUp = ref(false)
const previewing = ref(false)
const testing = ref(false)
const digestVisible = ref(false)
const digestText = ref('')
const latestBackup = ref(null)

// 接入注册：默认指向与 ERP 同域下的 FAQ 平台子路径，本地开发回落到 8082
const defaultFaqBase = (() => {
  const host = window.location.host
  if (host.includes('nohub.site')) {
    return `${window.location.protocol}//${host}/faq`
  }
  return 'http://127.0.0.1:8082'
})()

const onboard = reactive({
  baseUrl: defaultFaqBase,
  scene: 'REGISTER',
  phone: '',
  tenantName: '',
  appName: 'LiteERP 生产对接',
  smsCode: ''
})
const smsSending = ref(false)
const onboarding = ref(false)
const devCode = ref('')
const onboardResult = ref(null)

const onboardResultTitle = computed(() => {
  const r = onboardResult.value
  if (!r) {
    return ''
  }
  if (!r.ok) {
    return `接入失败：${r.message || r.code || '未知原因'}`
  }
  return r.testOk ? '接入成功，智能客服已可远程问答' : '凭据已保存，但连通性测试未通过'
})

async function sendOnboardSms() {
  if (!onboard.phone || !onboard.baseUrl) {
    ElMessage.warning('先填平台地址和手机号')
    return
  }
  smsSending.value = true
  try {
    const data = await faqApi.onboardSms({
      baseUrl: onboard.baseUrl,
      phone: onboard.phone,
      scene: onboard.scene
    })
    devCode.value = data.devCode || ''
    ElMessage.success(`验证码已发送，${data.ttlSeconds || 300} 秒内有效`)
  } catch (e) {
    devCode.value = ''
    ElMessage.error('验证码发送失败：' + (e?.message || e))
  } finally {
    smsSending.value = false
  }
}

async function submitOnboard() {
  if (!onboard.phone || !onboard.smsCode) {
    ElMessage.warning('手机号和验证码必须填')
    return
  }
  onboarding.value = true
  onboardResult.value = null
  try {
    const data = await faqApi.onboard({ ...onboard })
    onboardResult.value = data
    if (data.ok && data.testOk) {
      ElMessage.success('接入完成，智能客服已切换到新凭据')
    } else if (data.ok) {
      ElMessage.warning('凭据已保存，但测试未通过：' + (data.testMessage || ''))
    } else {
      ElMessage.error('接入失败：' + (data.message || data.code || ''))
    }
  } catch (e) {
    ElMessage.error('接入失败：' + (e?.message || e))
  } finally {
    onboarding.value = false
  }
}

const latestBackupText = computed(() => {
  const info = latestBackup.value
  if (!info || !info.found) {
    return '服务器上还没有备份包。用 scripts/backup.py 放到 backups/ 目录后，这里会显示时间。'
  }
  const mb = (info.sizeBytes / 1024 / 1024).toFixed(1)
  return `最近一次：${info.modifiedAt?.replace('T', ' ').slice(0, 16)} · ${mb} MB · ${info.fileName}`
})

async function save() {
  saving.value = true
  try {
    const payload = {}
    Object.keys(form).forEach((key) => {
      payload[key] = form[key] === null || form[key] === undefined ? '' : String(form[key])
    })
    await settingApi.save(payload)
    ElMessage.success('设置已保存')
  } finally {
    saving.value = false
  }
}

onMounted(load)

async function load() {
  const data = await settingApi.all()
  Object.assign(form, data)
  try {
    plugins.value = await settingApi.plugins()
  } catch (e) {
    ElMessage.error('插件列表加载失败：' + (e?.message || e))
  }
  try {
    latestBackup.value = await systemApi.backupLatest()
  } catch {
    latestBackup.value = null
  }
}

async function previewDigest() {
  previewing.value = true
  try {
    const data = await settingApi.digestPreview()
    digestText.value = data.content
    digestVisible.value = true
  } finally {
    previewing.value = false
  }
}

async function sendDigestTest() {
  testing.value = true
  try {
    const data = await settingApi.digestTest()
    const channel = { wecom: '企业微信', dingtalk: '钉钉', feishu: '飞书', generic: '通用 JSON' }[data.channel] || data.channel
    ElMessage.success(`已发送到${channel}，去群里看一眼`)
  } finally {
    testing.value = false
  }
}

async function downloadBackup() {
  backingUp.value = true
  try {
    const res = await systemApi.backup()
    // 后端出错时返回的是 JSON，不能盲目当 zip 存下来
    const type = res.headers?.['content-type'] || ''
    if (type.includes('application/json')) {
      const text = await new Response(res.data).text()
      const msg = JSON.parse(text).msg || '备份失败'
      ElMessage.error(msg)
      return
    }
    const url = URL.createObjectURL(res.data)
    const a = document.createElement('a')
    const stamp = new Date().toISOString().slice(0, 19).replace(/[-:T]/g, '')
    a.href = url
    a.download = `liteerp-backup-${stamp}.zip`
    a.click()
    URL.revokeObjectURL(url)
    ElMessage.success('备份已下载，建议再拷一份到别的机器')
  } catch (e) {
    ElMessage.error('备份失败：' + (e?.message || e))
  } finally {
    backingUp.value = false
  }
}
</script>

<style scoped>
.section-title {
  margin: 0 0 16px;
  font-size: 15px;
  font-weight: 600;
}

.digest-preview {
  margin: 0;
  padding: 12px 14px;
  background: #f7f8fa;
  border-radius: 6px;
  font-size: 13px;
  line-height: 1.8;
  white-space: pre-wrap;
  word-break: break-word;
}

.backup-latest {
  margin-top: 12px;
  font-size: 13px;
  color: var(--lite-text-muted);
}

.code-row {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.onboard-result {
  display: grid;
  gap: 4px;
  font-size: 13px;
  line-height: 1.7;
}
</style>
