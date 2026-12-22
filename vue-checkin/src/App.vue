<template>
  <div class="event-app" :lang="language === 'zh' ? 'zh-CN' : 'en'">
    <section class="mc-bg" :style="bgStyle" aria-hidden="true">
      <div class="hero-sheep">🐑</div>
      <div class="walking-flock">
        <div
          v-for="sheep in flock"
          :key="sheep.id"
          class="walking-sheep"
          :class="{ 'is-reversed': sheep.reversed }"
          :style="sheep.style"
        >
          <svg class="sheep-emoji" viewBox="0 0 100 100">
            <use href="/sheep-bg.svg?v=8#ram-head" />
          </svg>
        </div>
      </div>
      <div class="star-field">
        <div v-for="s in stars" :key="s.id" class="pixel-star" :style="s.style" />
      </div>
    </section>

    <main class="page-shell">
      <header class="site-header">
        <div class="brand-lockup">
          <div class="brand-mark" aria-hidden="true">27</div>
          <div>
            <p class="brand-title">ANNUAL CELEBRATION</p>
            <p class="brand-subtitle">{{ t('brandSubtitle') }}</p>
          </div>
        </div>
        <div class="header-actions">
          <button
            class="language-toggle"
            type="button"
            :aria-label="t('switchLanguage')"
            @click="toggleLanguage"
          >{{ language === 'zh' ? 'EN' : '中文' }}</button>
          <div class="event-badge"><span /> {{ t('eventBadge') }}</div>
        </div>
      </header>

      <section class="checkin-card">
        <div class="card-heading">
          <p class="eyebrow">{{ t('welcome') }}</p>
          <h1>{{ t('pageTitle') }}</h1>
          <p class="subtitle">{{ t('pageDescription') }}</p>
        </div>

        <form class="checkin-form" @submit.prevent="handleCheck">
          <label for="registration-code">{{ t('registrationCode') }}</label>
          <div class="input-row">
            <input
              id="registration-code"
              v-model="code"
              type="text"
              inputmode="numeric"
              pattern="\d*"
              maxlength="6"
              autocomplete="off"
              :placeholder="t('registrationPlaceholder')"
            />
            <button class="primary-button" type="submit" :disabled="checking">
              {{ checking ? t('checking') : t('checkSeat') }}
              <span aria-hidden="true">→</span>
            </button>
          </div>
          <p class="field-hint">{{ t('registrationHint') }}</p>
        </form>

        <div
          v-if="preview && preview.status !== 'found' && preview.status !== 'already_signed'"
          class="status-message error-message"
          role="alert"
        >
          <strong>{{ preview.status === 'not_found' ? t('codeNotFound') : t('requestFailed') }}</strong>
          <span v-if="preview.status === 'error'">{{ preview.message }}</span>
          <span v-else-if="preview.status === 'not_found'">{{ t('invalidCodeHelp') }}</span>
        </div>

        <section v-if="finalInfo" class="success-panel" aria-live="polite">
          <div class="success-heading">
            <div class="success-icon" aria-hidden="true">✓</div>
            <div>
              <p class="success-kicker">{{ t('checkInConfirmed') }}</p>
              <h2>{{ t('checkInComplete') }}</h2>
            </div>
            <span class="confirmed-badge">{{ t('confirmed') }}</span>
          </div>

          <div class="detail-grid">
            <div class="detail-item">
              <span>{{ t('table') }}</span>
              <strong>{{ finalInfo.table_number }}</strong>
            </div>
            <div class="detail-item">
              <span>{{ t('seat') }}</span>
              <strong v-if="finalInfo.seat_number && finalInfo.seat_number.toLowerCase() !== 'ffff'">
                {{ finalInfo.seat_number }} <em>{{ t('occupied') }}</em>
              </strong>
              <strong v-else>{{ t('unassigned') }}</strong>
            </div>
            <div class="detail-item lottery-code">
              <span>{{ t('lotteryCode') }}</span>
              <strong>{{ finalInfo.lottery_code }}</strong>
            </div>
          </div>

          <div class="qr-actions">
            <div class="qr-frame">
              <qrcode-vue3
                :value="String(finalInfo.lottery_code)"
                :width="120"
                :height="120"
              />
            </div>
            <div class="qr-copy">
              <p class="eyebrow">{{ t('yourLuckyNumber') }}</p>
              <h3>{{ t('saveLotteryCode') }}</h3>
              <p>{{ t('saveLotteryHint') }}</p>
              <button
                class="secondary-button"
                :disabled="resultChecking"
                @click="showLotteryResult"
              >
                {{ resultChecking ? t('checking') : t('queryResult') }}
                <span aria-hidden="true">→</span>
              </button>
            </div>
          </div>
        </section>
      </section>

      <footer class="page-footer">
        <span>2027 · YEAR OF THE GOAT</span>
        <span>{{ t('footerMessage') }}</span>
      </footer>
    </main>

    <div v-if="lotteryResultDialog" class="modal-overlay" @click.self="lotteryResultDialog = false">
      <div class="dialog-card" role="dialog" aria-modal="true" aria-labelledby="lottery-result-title">
        <div class="dialog-icon" aria-hidden="true">✦</div>
        <p class="eyebrow">{{ t('lotteryResult') }}</p>
        <h2 id="lottery-result-title">{{ t('lotteryResult') }}</h2>
        <div class="dialog-message" aria-live="polite">
          <span v-if="resultChecking">{{ t('checkingResult') }}</span>
          <span v-else-if="resultError">{{ resultError }}</span>
          <template v-else-if="lotteryResult">
            <p class="winning-record-count">
              <template v-if="language === 'zh'">
                {{ lotteryResult.winning_records }} 条{{ t('winningRecords') }}
              </template>
              <template v-else>
                {{ t('winningRecords') }}: {{ lotteryResult.winning_records }}
              </template>
            </p>
            <template v-if="lotteryResult.status === 'won'">
              <p><strong>{{ t('won') }}</strong></p>
              <p>{{ t('prize') }}{{ lotteryResult.prize || t('prizeNotSpecified') }}</p>
              <p v-if="lotteryResult.claimed" class="claim-status">
                {{ claimSuccess ? t('claimSuccess') : t('alreadyClaimed') }}
              </p>
              <template v-else>
                <p>{{ t('claimPrompt') }}</p>
                <p v-if="claimError" class="claim-error" role="alert">{{ claimError }}</p>
                <button
                  class="primary-button claim-button"
                  :disabled="claimChecking"
                  @click="confirmPrizeClaim"
                >
                  {{ claimChecking ? t('claiming') : t('confirmClaim') }}
                </button>
              </template>
            </template>
            <p v-else-if="lotteryResult.status === 'not_won'">{{ t('notWon') }}</p>
            <p v-else-if="lotteryResult.status === 'pending'">{{ t('resultPending') }}</p>
            <p v-else>{{ t('resultUnavailable') }}</p>
          </template>
          <span v-else>{{ t('resultUnavailable') }}</span>
        </div>
        <button class="primary-button dialog-close" @click="lotteryResultDialog = false">{{ t('gotIt') }}</button>
      </div>
    </div>

    <div v-if="confirmDialog" class="modal-overlay" @click.self="cancelCheck">
      <div class="dialog-card" role="dialog" aria-modal="true">
        <div class="dialog-icon" aria-hidden="true">✓</div>
        <p class="eyebrow">{{ t('confirmCheckIn') }}</p>
        <h2>{{ t('confirmDetails') }}</h2>
        <p class="dialog-message">
          {{ t('confirmTable') }} <strong>{{ preview.table_number }}</strong>.
        </p>
        <div class="dialog-actions">
          <button class="primary-button" @click="confirmCheck">{{ t('confirmCheckIn') }}</button>
          <button class="text-button" @click="cancelCheck">{{ t('goBack') }}</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import QrcodeVue3 from 'qrcode-vue3'

const messages = {
  zh: {
    brandSubtitle: '羊年新春年会 · 签到中心',
    eventBadge: '2027 羊年年会',
    switchLanguage: '切换到 English',
    welcome: '欢迎参加 2027 羊年年会',
    pageTitle: '年会签到',
    pageDescription: '输入六位注册码，查看座位并完成签到。',
    registrationCode: '注册码',
    registrationPlaceholder: '请输入 6 位数字',
    checking: '查询中…',
    checkSeat: '查询座位',
    registrationHint: '请输入报名成功后收到的六位注册码。',
    codeNotFound: '未找到注册码',
    requestFailed: '暂时无法查询',
    invalidCodeHelp: '请检查注册码，或联系现场工作人员。',
    checkInConfirmed: 'CHECK-IN CONFIRMED',
    checkInComplete: '签到完成',
    confirmed: '已确认',
    table: '桌号 · TABLE',
    seat: '座位 · SEAT',
    occupied: '已占用',
    unassigned: '未分配',
    lotteryCode: '抽奖码 · LOTTERY CODE',
    yourLuckyNumber: 'YOUR LUCKY NUMBER',
    saveLotteryCode: '保存抽奖码',
    saveLotteryHint: '请保存此页面或截图，方便参与现场抽奖。',
    queryResult: '查询中奖状态',
    footerMessage: '恭候莅临 · 祝您新春愉快',
    lotteryResult: '中奖查询',
    checkingResult: '正在查询中奖状态…',
    winningRecords: '中奖记录',
    won: '恭喜中奖！',
    prize: '奖项：',
    prizeNotSpecified: '奖品信息未登记，请咨询现场工作人员。',
    claimPrompt: '请前往领奖台领取奖品，领取后点击下方按钮确认。',
    confirmClaim: '确认领奖',
    claiming: '正在确认领奖…',
    claimSuccess: '领奖成功，祝您新春愉快。',
    alreadyClaimed: '该奖项已领取。',
    claimFailed: '领奖确认失败，请稍后重试或联系现场工作人员。',
    notWon: '很遗憾，您暂未中奖。',
    resultPending: '当前暂无中奖结果，请稍后再查询。',
    resultUnavailable: '中奖状态暂不可用，请稍后再试。',
    gotIt: '知道了',
    confirmCheckIn: '确认签到',
    confirmDetails: '确认签到信息',
    confirmTable: '您的桌号是',
    goBack: '返回修改',
    invalidRegistration: '请输入正确的 6 位数字注册码。',
    registrationClosed: '签到已关闭，请联系现场工作人员。',
    networkError: '网络暂时不可用，请稍后重试。',
    lotteryQueryError: '查询中奖状态失败，请稍后重试。'
  },
  en: {
    brandSubtitle: 'Lunar New Year Gala · Check-in',
    eventBadge: '2027 YEAR OF THE GOAT',
    switchLanguage: '切换到中文',
    welcome: 'WELCOME TO OUR 2027 LUNAR NEW YEAR GALA',
    pageTitle: 'Event Check-in',
    pageDescription: 'Enter your 6-digit registration code to find your seat and check in.',
    registrationCode: 'Registration code',
    registrationPlaceholder: 'Enter your 6-digit code',
    checking: 'Checking…',
    checkSeat: 'Find my seat',
    registrationHint: 'Use the 6-digit code from your registration confirmation.',
    codeNotFound: 'Registration code not found',
    requestFailed: 'Unable to complete the request',
    invalidCodeHelp: 'Check your code or ask an event team member for help.',
    checkInConfirmed: 'CHECK-IN CONFIRMED',
    checkInComplete: 'You are checked in',
    confirmed: 'Confirmed',
    table: 'Table',
    seat: 'Seat',
    occupied: 'Occupied',
    unassigned: 'Unassigned',
    lotteryCode: 'Lottery code',
    yourLuckyNumber: 'YOUR LUCKY NUMBER',
    saveLotteryCode: 'Save your lottery code',
    saveLotteryHint: 'Save or screenshot this page to join the event raffle.',
    queryResult: 'Check lottery result',
    footerMessage: 'Wishing you a joyful Lunar New Year',
    lotteryResult: 'Lottery result',
    checkingResult: 'Checking your result…',
    winningRecords: 'Winning records',
    won: 'Congratulations, you won!',
    prize: 'Prize: ',
    prizeNotSpecified: 'Prize details are not listed. Please ask the event team.',
    claimPrompt: 'Please go to the prize podium to collect your prize, then confirm below.',
    confirmClaim: 'Confirm prize claim',
    claiming: 'Confirming claim…',
    claimSuccess: 'Prize claim confirmed. Enjoy the event!',
    alreadyClaimed: 'This prize has already been claimed.',
    claimFailed: 'Unable to confirm the claim. Please try again or ask event staff.',
    notWon: 'Sorry, you did not win this time.',
    resultPending: 'The result is not available yet. Please check again later.',
    resultUnavailable: 'The result is temporarily unavailable. Please try again later.',
    gotIt: 'Got it',
    confirmCheckIn: 'Confirm check-in',
    confirmDetails: 'Confirm your details',
    confirmTable: 'Your assigned table is',
    goBack: 'Go back',
    invalidRegistration: 'Please enter a valid 6-digit registration code.',
    registrationClosed: 'Check-in is closed. Please contact the event team.',
    networkError: 'Network error. Please try again.',
    lotteryQueryError: 'Unable to retrieve your result. Please try again.'
  }
}

const language = ref(localStorage.getItem('annual-gala-language') === 'en' ? 'en' : 'zh')
const t = (key) => messages[language.value][key] || key

function toggleLanguage() {
  language.value = language.value === 'zh' ? 'en' : 'zh'
  localStorage.setItem('annual-gala-language', language.value)
  document.documentElement.lang = language.value === 'zh' ? 'zh-CN' : 'en'
}

const code = ref('')
const flock = [
  { id: 1, top: '12%', size: '42px', duration: '38s', delay: '0s', reversed: false },
  { id: 2, top: '17%', size: '34px', duration: '31s', delay: '0s', reversed: true },
  { id: 3, top: '22%', size: '38px', duration: '35s', delay: '0s', reversed: false },
  { id: 4, top: '27%', size: '30px', duration: '43s', delay: '0s', reversed: true },
  { id: 5, top: '73%', size: '42px', duration: '35s', delay: '0s', reversed: true },
  { id: 6, top: '78%', size: '36px', duration: '29s', delay: '0s', reversed: false },
  { id: 7, top: '83%', size: '32px', duration: '27s', delay: '0s', reversed: true },
  { id: 8, top: '88%', size: '40px', duration: '37s', delay: '0s', reversed: false },
  { id: 9, top: '92%', size: '30px', duration: '33s', delay: '0s', reversed: true }
].map((sheep, index) => ({
  ...sheep,
  style: {
    top: sheep.top,
    '--sheep-size': sheep.size,
    '--walk-duration': sheep.duration,
    '--walk-delay': sheep.delay,
    '--start-offset': `${index * 14 - 12}vw`
  }
}))
const preview = ref(null)
const confirmDialog = ref(false)
const finalInfo = ref(null)
const checking = ref(false)
const lotteryResultDialog = ref(false)
const resultChecking = ref(false)
const lotteryResult = ref(null)
const resultError = ref('')
const claimChecking = ref(false)
const claimSuccess = ref(false)
const claimError = ref('')
const apiBaseUrl = import.meta.env.VITE_API_BASE_URL || ''

/* -------- 工具：调后端 -------- */
async function apiPreview(regCode) {
  const res = await fetch(`${apiBaseUrl}/api/checkin?preview=1`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ reg_code: regCode })
  })

  // 1. 注册码错误
  if (res.status === 404) return { status: 'not_found' }

  // 2. 注册关闭（未签到+开关关）
  if (res.status === 403) {
    throw new Error(t('registrationClosed'))
  }

  if (!res.ok) throw new Error(t('networkError'))
  return res.json()
}


async function apiCheckIn(regCode) {
  const res = await fetch(`${apiBaseUrl}/api/checkin?preview=0`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ reg_code: regCode })
  })

  if (res.status === 404) {
    return { status: 'not_found' }
  }

  if (res.status === 403) {
    throw new Error(t('registrationClosed'))
  }

  if (!res.ok) throw new Error(t('networkError'))
  return res.json()
}


/* -------- 第一次 Check:仅预览 -------- */
async function handleCheck() {
  if (code.value.length !== 6) {
    preview.value = { status: 'error', message: t('invalidRegistration') }
    return
  }
  checking.value = true
  try {
    const res = await apiPreview(code.value)
    preview.value = res
    if (res.status === 'already_signed') {
      finalInfo.value = {
        lottery_code: res.lottery_code,
        table_number: res.table_number,
        seat_number: res.seat_number
      }
    } else if (res.status === 'found') {
      confirmDialog.value = true
    }
  } catch (e) {
    preview.value = { status: 'error', message: e.message }
  } finally {
    checking.value = false
  }
}

/* -------- 点 Yes:真正写库 -------- */
async function confirmCheck() {
  try {
    const res = await apiCheckIn(code.value)
    if (res.status === 'found' || res.status === 'already_signed') {
      finalInfo.value = {
        table_number: res.table_number,
        lottery_code: code.value,
        seat_number: res.seat_number
      }
    }
  } catch (e) {
    preview.value = { status: 'error', message: e.message }
  } finally {
    confirmDialog.value = false
  }
}

function cancelCheck() {
  confirmDialog.value = false
}

async function showLotteryResult() {
  lotteryResultDialog.value = true
  resultChecking.value = true
  lotteryResult.value = null
  resultError.value = ''
  claimSuccess.value = false
  claimError.value = ''

  try {
    const res = await fetch(`${apiBaseUrl}/api/award/result`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ reg_code: code.value })
    })
    if (!res.ok) throw new Error(t('lotteryQueryError'))
    lotteryResult.value = await res.json()
  } catch (e) {
    resultError.value = e.message || t('lotteryQueryError')
  } finally {
    resultChecking.value = false
  }
}

async function confirmPrizeClaim() {
  if (!lotteryResult.value || lotteryResult.value.status !== 'won' || lotteryResult.value.claimed) return

  claimChecking.value = true
  claimError.value = ''
  claimSuccess.value = false
  try {
    const res = await fetch(`${apiBaseUrl}/api/award/special-claim`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ reg_code: code.value })
    })
    if (res.status === 409) {
      const body = await res.json()
      if (body.detail === 'Prize already claimed') {
        lotteryResult.value = { ...lotteryResult.value, claimed: true }
        return
      }
    }
    if (!res.ok) throw new Error(t('claimFailed'))

    const body = await res.json()
    if (!body.claimed) throw new Error(t('claimFailed'))
    lotteryResult.value = { ...lotteryResult.value, claimed: true }
    claimSuccess.value = true
  } catch (e) {
    claimError.value = e.message || t('claimFailed')
  } finally {
    claimChecking.value = false
  }
}

/* ===== 背景图 ===== */
const bgStyle = { background: 'url(/sheep-bg.svg?v=8) center/cover no-repeat' }


/* ===== 随机金色✨ ===== */
const stars = ref([])
onMounted(() => {
  document.documentElement.lang = language.value === 'zh' ? 'zh-CN' : 'en'
  for (let i = 0; i < 22; i++) {
    stars.value.push({
      id: i,
      style: {
        left: `${Math.random() * 100}%`,
        animationDuration: `${3 + Math.random() * 4}s`,
        animationDelay: `${Math.random() * 6}s`,
        '--scale': 1.5 + Math.random()
      }
    })
  }
})

</script>


<style scoped>
:global(body) {
  min-width: 320px;
  margin: 0;
}

* {
  box-sizing: border-box;
  font-family: Inter, "Segoe UI", "Microsoft YaHei", sans-serif;
  image-rendering: auto;
}

.event-app {
  --gold: #f2c879;
  --gold-light: #ffe2a5;
  --ink: #28151a;
  --muted: #cbbdc0;
  position: relative;
  isolation: isolate;
  min-height: 100vh;
  overflow: hidden;
  background: #210c13;
  color: #fffaf4;
}

.mc-bg {
  position: fixed;
  inset: 0;
  z-index: 0;
  overflow: hidden;
  pointer-events: none;
  background-position: center;
  background-size: cover;
  transform: scale(1.02);
}

.mc-bg::after {
  position: absolute;
  inset: 0;
  z-index: 0;
  content: "";
  background:
    radial-gradient(ellipse at 72% 28%, rgba(225, 175, 101, 0.12), transparent 58%),
    linear-gradient(115deg, rgba(28, 8, 15, 0.58), rgba(50, 13, 23, 0.42) 52%, rgba(24, 9, 15, 0.62));
}

.walking-flock {
  position: absolute;
  inset: 0;
  z-index: 1;
  overflow: hidden;
  pointer-events: none;
}

.hero-sheep {
  position: absolute;
  right: 1%;
  bottom: 14%;
  z-index: 1;
  font-size: clamp(100px, 12vw, 140px);
  line-height: 1;
  opacity: 0.8;
  filter: grayscale(1) sepia(0.9) saturate(1.25) hue-rotate(340deg) brightness(0.82)
    drop-shadow(0 6px 12px rgba(28, 8, 15, 0.38));
  animation: sheep-bob 1.4s ease-in-out infinite alternate;
}

.walking-sheep {
  position: absolute;
  left: var(--start-offset);
  width: var(--sheep-size);
  opacity: 0.58;
  filter: drop-shadow(0 2px 6px rgba(12, 21, 19, 0.4));
  animation: sheep-stroll var(--walk-duration) linear var(--walk-delay) infinite;
}

.walking-sheep .sheep-emoji {
  display: block;
  width: 100%;
  height: auto;
  animation: sheep-bob 0.7s ease-in-out infinite alternate;
}

.walking-sheep.is-reversed .sheep-emoji {
  transform: scaleX(-1);
}

@keyframes sheep-stroll {
  from { translate: 0 0; }
  to { translate: calc(100vw + var(--sheep-size)) 0; }
}

@keyframes sheep-bob {
  to { translate: 0 -3px; }
}

.star-field {
  position: absolute;
  inset: 0;
  z-index: 2;
  overflow: hidden;
}

.pixel-star {
  position: absolute;
  top: -8px;
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: var(--gold-light);
  box-shadow: 0 0 14px 3px rgba(242, 200, 121, 0.5);
  animation: starFall linear infinite;
}

@keyframes starFall {
  to { transform: translateY(110vh) scale(var(--scale, 1)); }
}

@media (prefers-reduced-motion: reduce) {
  .hero-sheep,
  .walking-sheep,
  .walking-sheep .sheep-emoji,
  .pixel-star {
    animation: none;
  }
}

@media (max-width: 720px) {
  .hero-sheep {
    right: 4%;
    bottom: 8%;
    font-size: 64px;
  }
}
.page-shell {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  width: min(100% - 40px, 1080px);
  min-height: 100vh;
  margin: 0 auto;
  padding: 28px 0 22px;
}

.site-header,
.brand-lockup,
.event-badge,
.success-heading,
.qr-actions,
.input-row,
.header-actions {
  display: flex;
  align-items: center;
}

.site-header {
  justify-content: space-between;
  gap: 20px;
  margin-bottom: clamp(32px, 8vh, 78px);
}

.header-actions { gap: 10px; }
.brand-lockup { gap: 12px; }

.brand-mark {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border: 1px solid rgba(242, 200, 121, 0.55);
  border-radius: 14px;
  background: linear-gradient(145deg, rgba(242, 200, 121, 0.2), rgba(111, 42, 48, 0.24));
  color: var(--gold-light);
  font-size: 15px;
  font-weight: 800;
  letter-spacing: -1px;
}

.brand-title,
.brand-subtitle,
.eyebrow,
.success-kicker,
.field-hint,
.page-footer,
.detail-item > span {
  margin: 0;
}

.brand-title {
  color: #fffaf4;
  font-size: 11px;
  font-weight: 750;
  letter-spacing: 0.16em;
}

.brand-subtitle {
  margin-top: 4px;
  color: #d7c7c7;
  font-size: 12px;
}

.event-badge {
  gap: 8px;
  padding: 9px 13px;
  border: 1px solid rgba(255, 255, 255, 0.16);
  border-radius: 999px;
  background: rgba(37, 16, 22, 0.35);
  color: #f6e8df;
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.12em;
}

.event-badge span {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #8ed3a0;
  box-shadow: 0 0 0 4px rgba(142, 211, 160, 0.12);
}

.language-toggle {
  min-height: 36px;
  padding: 0 12px;
  border: 1px solid rgba(242, 200, 121, 0.42);
  border-radius: 999px;
  background: rgba(37, 16, 22, 0.48);
  color: var(--gold-light);
  cursor: pointer;
  font-size: 11px;
  font-weight: 700;
}

.language-toggle:hover {
  background: rgba(242, 200, 121, 0.12);
}

.checkin-card {
  width: min(100%, 640px);
  margin: auto;
  padding: clamp(26px, 5vw, 52px);
  border: 1px solid rgba(255, 245, 230, 0.17);
  border-radius: 26px;
  background: linear-gradient(145deg, rgba(53, 26, 34, 0.91), rgba(38, 19, 26, 0.88));
  box-shadow: 0 32px 90px rgba(8, 3, 5, 0.38), inset 0 1px rgba(255, 255, 255, 0.08);
  backdrop-filter: blur(20px);
}

.eyebrow {
  color: var(--gold);
  font-size: 10px;
  font-weight: 750;
  letter-spacing: 0.19em;
}

.card-heading h1 {
  margin: 11px 0 8px;
  color: #fffaf4;
  font-size: clamp(32px, 6vw, 46px);
  font-weight: 750;
  letter-spacing: 0.04em;
}

.subtitle {
  margin: 0;
  color: var(--muted);
  font-size: 14px;
  line-height: 1.8;
}

.checkin-form { margin-top: 34px; }

.checkin-form label {
  display: block;
  margin-bottom: 10px;
  color: #fff7ed;
  font-size: 13px;
  font-weight: 650;
}

.checkin-form label span {
  margin-left: 7px;
  color: #aa989b;
  font-size: 9px;
  font-weight: 500;
  letter-spacing: 0.1em;
}

.input-row { gap: 10px; }

.input-row input {
  min-width: 0;
  flex: 1;
  height: 52px;
  margin: 0;
  padding: 0 16px;
  border: 1px solid rgba(255, 255, 255, 0.17);
  border-radius: 12px;
  outline: none;
  background: rgba(19, 8, 12, 0.44);
  color: #fffaf4;
  font-size: 15px;
  font-weight: 550;
  letter-spacing: 0.12em;
  text-shadow: none;
  transition: border-color 160ms ease, box-shadow 160ms ease;
}

.input-row input::placeholder { color: #9c8b8d; text-shadow: none; }
.input-row input:focus {
  border-color: rgba(242, 200, 121, 0.8);
  box-shadow: 0 0 0 4px rgba(242, 200, 121, 0.12);
}

.primary-button,
.secondary-button {
  display: inline-flex;
  min-height: 48px;
  align-items: center;
  justify-content: center;
  gap: 12px;
  padding: 0 20px;
  border: 1px solid transparent;
  border-radius: 12px;
  cursor: pointer;
  font-size: 13px;
  font-weight: 750;
  transition: transform 160ms ease, filter 160ms ease, background 160ms ease;
}

.primary-button {
  background: linear-gradient(135deg, #f8d994, #eab85f);
  color: #321b16;
  box-shadow: 0 8px 20px rgba(220, 159, 73, 0.18);
}

.primary-button:hover:not(:disabled),
.secondary-button:hover:not(:disabled) {
  filter: brightness(1.07);
  transform: translateY(-1px);
}

.primary-button:disabled,
.secondary-button:disabled { cursor: wait; opacity: 0.7; }

.field-hint {
  margin-top: 9px;
  color: #a9979a;
  font-size: 11px;
}

.status-message {
  display: flex;
  flex-direction: column;
  gap: 5px;
  margin-top: 18px;
  padding: 13px 15px;
  border-radius: 12px;
  font-size: 12px;
  line-height: 1.6;
}

.error-message {
  border: 1px solid rgba(248, 135, 125, 0.24);
  background: rgba(133, 44, 49, 0.24);
  color: #ffd1ca;
}

.success-panel {
  margin-top: 30px;
  padding-top: 25px;
  border-top: 1px solid rgba(255, 255, 255, 0.12);
}

.success-heading { gap: 13px; }

.success-icon {
  display: grid;
  width: 42px;
  height: 42px;
  flex: 0 0 42px;
  place-items: center;
  border: 1px solid rgba(142, 211, 160, 0.34);
  border-radius: 50%;
  background: rgba(81, 151, 105, 0.2);
  color: #a7e4b7;
  font-size: 20px;
}

.success-kicker {
  color: #a7e4b7;
  font-size: 9px;
  font-weight: 750;
  letter-spacing: 0.14em;
}

.success-heading h2 {
  margin: 3px 0 0;
  color: #fffaf4;
  font-size: 21px;
}

.confirmed-badge {
  margin-left: auto;
  padding: 7px 10px;
  border: 1px solid rgba(142, 211, 160, 0.24);
  border-radius: 999px;
  background: rgba(81, 151, 105, 0.13);
  color: #a7e4b7;
  font-size: 11px;
}

.detail-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  margin-top: 22px;
}

.detail-item {
  min-width: 0;
  padding: 13px;
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.045);
}

.detail-item > span {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  color: #bdadaf;
  font-size: 11px;
}

.detail-item small {
  color: #88797c;
  font-size: 8px;
  letter-spacing: 0.08em;
}

.detail-item strong {
  display: block;
  overflow-wrap: anywhere;
  margin-top: 7px;
  color: #fffaf4;
  font-size: 17px;
}

.detail-item em {
  color: #a7e4b7;
  font-size: 10px;
  font-style: normal;
  font-weight: 550;
}

.qr-actions {
  gap: 19px;
  margin-top: 12px;
  padding: 16px;
  border-radius: 15px;
  background: rgba(10, 4, 7, 0.22);
}

.qr-frame {
  display: grid;
  flex: 0 0 144px;
  width: 144px;
  height: 144px;
  place-items: center;
  border-radius: 12px;
  background: #fff;
}

.qr-copy h3 {
  margin: 7px 0;
  color: #fffaf4;
  font-size: 18px;
}

.qr-copy > p:not(.eyebrow) {
  margin: 0;
  color: #bdadaf;
  font-size: 12px;
  line-height: 1.7;
}

.secondary-button {
  min-height: 40px;
  margin-top: 13px;
  padding: 0 14px;
  border-color: rgba(242, 200, 121, 0.35);
  background: rgba(242, 200, 121, 0.09);
  color: var(--gold-light);
}

.page-footer {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding-top: 26px;
  color: rgba(255, 250, 244, 0.6);
  font-size: 10px;
}

.page-footer span:first-child { letter-spacing: 0.13em; }

.modal-overlay {
  position: fixed;
  z-index: 10;
  inset: 0;
  display: grid;
  place-items: center;
  overflow-y: auto;
  padding: 20px;
  background: rgba(15, 5, 9, 0.72);
  backdrop-filter: blur(8px);
}

.dialog-card {
  width: min(100%, 430px);
  padding: 30px;
  border: 1px solid rgba(255, 245, 230, 0.18);
  border-radius: 22px;
  background: linear-gradient(145deg, #45232b, #2d1720);
  box-shadow: 0 28px 80px rgba(0, 0, 0, 0.42);
  text-align: center;
}

.dialog-icon {
  display: grid;
  width: 48px;
  height: 48px;
  place-items: center;
  margin: 0 auto 15px;
  border: 1px solid rgba(242, 200, 121, 0.32);
  border-radius: 16px;
  background: rgba(242, 200, 121, 0.1);
  color: var(--gold-light);
  font-size: 22px;
}

.dialog-card h2 {
  margin: 8px 0;
  color: #fffaf4;
  font-size: 22px;
}

.dialog-message {
  margin: 12px 0 22px;
  color: #d1c1c2;
  font-size: 14px;
  line-height: 1.8;
}

.dialog-message p { margin: 10px 0; }
.winning-record-count { color: #fffaf4; font-weight: 700; }
.claim-status { color: #bce6c2; }
.claim-error { color: #ffd1ca; }
.claim-button { width: 100%; margin-top: 8px; }
.dialog-message strong { color: var(--gold-light); }
.dialog-close { width: 100%; }

.dialog-actions {
  display: grid;
  gap: 10px;
}

.text-button {
  min-height: 40px;
  border: 0;
  background: transparent;
  color: #d1c1c2;
  cursor: pointer;
  font-size: 13px;
}

@media (max-width: 640px) {
  .page-shell { width: min(100% - 28px, 520px); padding-top: 18px; }
  .site-header { margin-bottom: 34px; }
  .brand-title { font-size: 9px; }
  .brand-subtitle { font-size: 11px; }
  .event-badge { padding: 8px 10px; font-size: 8px; }
  .brand-mark { width: 40px; height: 40px; }
  .header-actions { gap: 6px; }
  .language-toggle { min-height: 34px; padding: 0 9px; font-size: 10px; }
  .checkin-card { border-radius: 20px; }
  .input-row { align-items: stretch; flex-direction: column; }
  .input-row input { flex: auto; width: 100%; }
  .input-row .primary-button { width: 100%; }
  .detail-grid { grid-template-columns: 1fr 1fr; }
  .lottery-code { grid-column: 1 / -1; }
  .qr-actions { align-items: flex-start; flex-direction: column; }
  .qr-frame { align-self: center; }
  .qr-copy { width: 100%; text-align: center; }
  .qr-copy .secondary-button { width: 100%; }
  .page-footer { flex-direction: column; align-items: center; text-align: center; }
}
</style>
