import { useCallback, useEffect, useState } from 'react'
import { Copy, KeyRound, Lock, Pause, Play, Plus, RefreshCw, Shuffle, Trash2 } from 'lucide-react'
import {
  clearGateAdminToken, createGatePassword, deleteGatePassword, fetchGateLogs, fetchGatePasswords,
  hasGateAdminToken, unlockGateAdmin, updateGatePassword,
} from '../api/gate'
import DataTable from '../components/DataTable'
import { useToast } from '../context/ToastContext'
import './MasterGatePage.css'

const RESULT_LABELS = { success: '成功', invalid: '誤り', expired: '期限切れ・停止', locked: '試行回数超過' }
const DURATION_LABELS = { days: '日数指定', forever: '永続' }
const DAY_PRESETS = [1, 3, 7, 14, 30]
const MAX_DAYS = 365

function durationLabel(row) {
  return row.duration === 'days' ? `${row.days}日` : DURATION_LABELS[row.duration] || row.duration
}

function formatDateTime(value) {
  if (!value) return '―'
  return new Date(value).toLocaleString('ja-JP', {
    year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
  })
}

// 読みやすい英数字（0/O、1/l などの紛らわしい文字を除く）で 10 文字のパスワードを作る
function randomKeyword() {
  const chars = 'abcdefghjkmnpqrstuvwxyz23456789'
  const values = crypto.getRandomValues(new Uint32Array(10))
  return Array.from(values, (v) => chars[v % chars.length]).join('')
}

// ブラウザ情報（User-Agent）を短く要約する
function summarizeUserAgent(ua) {
  if (!ua) return '―'
  const os = /iPhone|iPad/.test(ua) ? 'iOS' : /Android/.test(ua) ? 'Android' : /Windows/.test(ua) ? 'Windows'
    : /Mac OS X/.test(ua) ? 'Mac' : 'その他'
  const browser = /Edg\//.test(ua) ? 'Edge' : /Chrome\//.test(ua) ? 'Chrome' : /Firefox\//.test(ua) ? 'Firefox'
    : /Safari\//.test(ua) ? 'Safari' : 'その他'
  return `${os} / ${browser}`
}

function isAdminTokenError(error) {
  return error.response?.status === 403 && error.response?.data?.code !== 'gate_required'
}

function UnlockForm({ onUnlocked }) {
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')

  const handleSubmit = async (event) => {
    event.preventDefault()
    setError('')
    try {
      await unlockGateAdmin(password)
      onUnlocked()
    } catch {
      setError('パスワードが正しくありません')
    }
  }

  return (
    <form className="gate-admin__unlock" onSubmit={handleSubmit}>
      <Lock size={28} />
      <h2>管理用パスワードを入力してください</h2>
      <p>入口パスワードの発行・停止とアクセスログを見るには、確認が必要です（2時間有効）</p>
      <input
        type="password"
        inputMode="numeric"
        autoComplete="off"
        value={password}
        onChange={(event) => setPassword(event.target.value)}
        autoFocus
        required
      />
      {error && <p className="gate-admin__error">{error}</p>}
      <button type="submit" className="btn btn-primary">
        <KeyRound size={16} />
        確認する
      </button>
    </form>
  )
}

function IssueForm({ onIssued, onAuthError }) {
  const { showToast } = useToast()
  const [keyword, setKeyword] = useState(randomKeyword)
  const [duration, setDuration] = useState('days')
  const [days, setDays] = useState('14')
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)

  const handleSubmit = async (event) => {
    event.preventDefault()
    setError('')
    const dayCount = Number(days)
    if (duration === 'days' && !(Number.isInteger(dayCount) && dayCount >= 1 && dayCount <= MAX_DAYS)) {
      setError(`日数は1〜${MAX_DAYS}日で指定してください`)
      return
    }
    setIsSubmitting(true)
    try {
      const payload = { keyword: keyword.trim(), duration, note: note.trim() }
      if (duration === 'days') payload.days = dayCount
      const created = await createGatePassword(payload)
      showToast(`入口パスワードを発行しました: ${created.keyword}`)
      setKeyword(randomKeyword())
      setNote('')
      onIssued()
    } catch (err) {
      if (isAdminTokenError(err)) return onAuthError()
      const data = err.response?.data
      if (data?.keyword?.[0]?.includes('already exists')) setError('このパスワードはすでに発行されています')
      else setError(data?.keyword?.[0] || data?.days?.[0] || '発行に失敗しました')
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <form className="gate-admin__issue" onSubmit={handleSubmit}>
      <div className="field gate-admin__keyword">
        <label htmlFor="gate-keyword">パスワード（キーワード）</label>
        <div className="gate-admin__keyword-row">
          <input
            id="gate-keyword"
            value={keyword}
            onChange={(event) => setKeyword(event.target.value)}
            minLength={4}
            maxLength={64}
            required
          />
          <button type="button" className="btn btn-secondary" onClick={() => setKeyword(randomKeyword())} title="ランダムに作る">
            <Shuffle size={16} />
          </button>
        </div>
      </div>
      <div className="field">
        <span className="gate-admin__label">期間</span>
        <div className="gate-admin__durations" role="radiogroup" aria-label="期間">
          {Object.entries(DURATION_LABELS).map(([value, label]) => (
            <label key={value} className={`gate-admin__duration ${duration === value ? 'is-selected' : ''}`}>
              <input type="radio" name="duration" value={value} checked={duration === value} onChange={() => setDuration(value)} />
              {label}
            </label>
          ))}
        </div>
      </div>
      {duration === 'days' && (
        <div className="field gate-admin__days">
          <label htmlFor="gate-days">日数</label>
          <div className="gate-admin__days-row">
            <input
              id="gate-days"
              type="number"
              inputMode="numeric"
              min={1}
              max={MAX_DAYS}
              step={1}
              value={days}
              onChange={(event) => setDays(event.target.value)}
              required
            />
            <span className="gate-admin__days-unit">日間</span>
            <div className="gate-admin__day-presets">
              {DAY_PRESETS.map((value) => (
                <button
                  key={value}
                  type="button"
                  className={`gate-admin__day-preset ${Number(days) === value ? 'is-selected' : ''}`}
                  onClick={() => setDays(String(value))}
                >
                  {value}日
                </button>
              ))}
            </div>
          </div>
        </div>
      )}
      <div className="field gate-admin__note">
        <label htmlFor="gate-note">メモ（渡す相手など）</label>
        <input id="gate-note" value={note} onChange={(event) => setNote(event.target.value)} maxLength={200} placeholder="例: ○○社 デモ用" />
      </div>
      <button type="submit" className="btn btn-primary gate-admin__issue-btn" disabled={isSubmitting}>
        <Plus size={16} />
        発行
      </button>
      {error && <p className="gate-admin__error gate-admin__issue-error">{error}</p>}
    </form>
  )
}

function statusOf(row) {
  if (!row.is_active) return { label: '停止中', tone: 'muted' }
  if (!row.is_usable) return { label: '期限切れ', tone: 'negative' }
  return { label: '有効', tone: 'positive' }
}

function LogTable({ passwords, reloadKey, onAuthError }) {
  const [filters, setFilters] = useState({ password: '', result: '' })
  const [page, setPage] = useState(1)
  const [data, setData] = useState(null)

  useEffect(() => {
    const params = Object.fromEntries(Object.entries(filters).filter(([, v]) => v))
    fetchGateLogs(params, page)
      .then(setData)
      .catch((err) => (isAdminTokenError(err) ? onAuthError() : setData({ count: 0, results: [] })))
  }, [filters, page, reloadKey, onAuthError])

  const setFilter = (key, value) => {
    setFilters((prev) => ({ ...prev, [key]: value }))
    setPage(1)
  }

  const columns = [
    { key: 'created_at', header: '日時', render: (row) => formatDateTime(row.created_at) },
    {
      key: 'password',
      header: 'パスワード',
      render: (row) => (row.password_keyword
        ? <code className="gate-admin__code">{row.password_keyword}</code>
        : <span className="gate-admin__muted">{row.entered ? `（入力: ${row.entered}）` : '―'}</span>),
    },
    {
      key: 'result',
      header: '結果',
      render: (row) => <span className={`gate-admin__pill gate-admin__pill--${row.result === 'success' ? 'positive' : 'negative'}`}>{RESULT_LABELS[row.result]}</span>,
    },
    { key: 'ip_address', header: 'IPアドレス', render: (row) => row.ip_address || '―' },
    { key: 'user_agent', header: 'ブラウザ', render: (row) => <span title={row.user_agent}>{summarizeUserAgent(row.user_agent)}</span> },
    { key: 'referer', header: '参照元', render: (row) => <span className="gate-admin__referer" title={row.referer}>{row.referer || '―'}</span> },
  ]

  const totalPages = data ? Math.max(Math.ceil(data.count / 20), 1) : 1

  return (
    <>
      <div className="gate-admin__filters">
        <select value={filters.password} onChange={(event) => setFilter('password', event.target.value)} aria-label="パスワードで絞り込む">
          <option value="">すべてのパスワード</option>
          {passwords.map((p) => <option key={p.id} value={p.id}>{p.keyword}{p.note ? `（${p.note}）` : ''}</option>)}
        </select>
        <select value={filters.result} onChange={(event) => setFilter('result', event.target.value)} aria-label="結果で絞り込む">
          <option value="">すべての結果</option>
          {Object.entries(RESULT_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        {data && <span className="gate-admin__muted">{data.count}件（90日分を保存）</span>}
      </div>
      {data === null ? (
        <p className="settings-page__loading">読み込み中…</p>
      ) : (
        <DataTable columns={columns} rows={data.results} rowKey={(row) => row.id} emptyMessage="アクセスの記録はまだありません" />
      )}
      {totalPages > 1 && (
        <div className="gate-admin__pager">
          <button type="button" className="btn btn-secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>前へ</button>
          <span>{page} / {totalPages}</span>
          <button type="button" className="btn btn-secondary" disabled={page >= totalPages} onClick={() => setPage(page + 1)}>次へ</button>
        </div>
      )}
    </>
  )
}

// マスター向け：デモ入口（ログイン画面より手前）のパスワードの発行・管理と、アクセスログ
export default function MasterGatePage() {
  const { showToast } = useToast()
  const [unlocked, setUnlocked] = useState(hasGateAdminToken)
  const [passwords, setPasswords] = useState(null)
  const [reloadKey, setReloadKey] = useState(0)

  const lock = useCallback(() => {
    clearGateAdminToken()
    setUnlocked(false)
    setPasswords(null)
  }, [])

  const handleAuthError = useCallback(() => {
    showToast('確認の有効期限が切れました。もう一度管理用パスワードを入力してください', 'error')
    lock()
  }, [lock, showToast])

  const loadPasswords = useCallback(() => {
    fetchGatePasswords()
      .then(setPasswords)
      .catch((err) => (isAdminTokenError(err) ? handleAuthError() : showToast('一覧の取得に失敗しました', 'error')))
  }, [handleAuthError, showToast])

  useEffect(() => {
    if (unlocked) loadPasswords()
  }, [unlocked, loadPasswords])

  const refresh = () => {
    loadPasswords()
    setReloadKey((key) => key + 1)
  }

  const toggleActive = async (row) => {
    try {
      await updateGatePassword(row.id, { is_active: !row.is_active })
      showToast(row.is_active ? `停止しました: ${row.keyword}` : `再開しました: ${row.keyword}`)
      loadPasswords()
    } catch (err) {
      if (isAdminTokenError(err)) handleAuthError()
      else showToast('変更に失敗しました', 'error')
    }
  }

  const remove = async (row) => {
    if (!window.confirm(`「${row.keyword}」を削除しますか？\nアクセスログは残りますが、パスワードとのひも付きは外れます。`)) return
    try {
      await deleteGatePassword(row.id)
      showToast(`削除しました: ${row.keyword}`)
      refresh()
    } catch (err) {
      if (isAdminTokenError(err)) handleAuthError()
      else showToast('削除に失敗しました', 'error')
    }
  }

  const copy = async (keyword) => {
    try {
      await navigator.clipboard.writeText(keyword)
      showToast('コピーしました')
    } catch {
      showToast('コピーできませんでした', 'error')
    }
  }

  if (!unlocked) {
    return (
      <div className="gate-admin">
        <UnlockForm onUnlocked={() => setUnlocked(true)} />
      </div>
    )
  }

  const columns = [
    {
      key: 'keyword',
      header: 'パスワード',
      render: (row) => (
        <span className="gate-admin__keyword-cell">
          <code className="gate-admin__code">{row.keyword}</code>
          <button type="button" className="icon-btn" onClick={() => copy(row.keyword)} aria-label="コピー" title="コピー">
            <Copy size={14} />
          </button>
        </span>
      ),
    },
    { key: 'duration', header: '期間', render: durationLabel },
    { key: 'expires_at', header: '有効期限', render: (row) => (row.expires_at ? formatDateTime(row.expires_at) : 'なし') },
    {
      key: 'status',
      header: '状態',
      render: (row) => {
        const { label, tone } = statusOf(row)
        return <span className={`gate-admin__pill gate-admin__pill--${tone}`}>{label}</span>
      },
    },
    { key: 'use_count', header: '利用', render: (row) => `${row.use_count}回` },
    { key: 'last_used_at', header: '最終利用', render: (row) => formatDateTime(row.last_used_at) },
    { key: 'note', header: 'メモ', render: (row) => row.note || '―' },
    { key: 'created_at', header: '発行', render: (row) => `${formatDateTime(row.created_at)}${row.created_by_name ? `（${row.created_by_name}）` : ''}` },
    {
      key: 'actions',
      header: '',
      render: (row) => (
        <span className="gate-admin__actions">
          <button type="button" className="btn btn-secondary" onClick={() => toggleActive(row)}>
            {row.is_active ? <Pause size={14} /> : <Play size={14} />}
            {row.is_active ? '停止' : '再開'}
          </button>
          <button type="button" className="icon-btn" onClick={() => remove(row)} aria-label="削除" title="削除">
            <Trash2 size={14} />
          </button>
        </span>
      ),
    },
  ]

  return (
    <div className="gate-admin">
      <div className="gate-admin__header">
        <div>
          <h1>入口パスワード</h1>
          <p>ログイン画面より手前で入力してもらうパスワードです。相手ごとに発行すると、誰がいつ入ったかをアクセスログで確認できます</p>
        </div>
        <div className="gate-admin__header-actions">
          <button type="button" className="btn btn-secondary" onClick={refresh}>
            <RefreshCw size={16} />
            更新
          </button>
          <button type="button" className="btn btn-secondary" onClick={lock}>
            <Lock size={16} />
            ロック
          </button>
        </div>
      </div>

      <section className="gate-admin__section">
        <h2>パスワード発行</h2>
        <IssueForm onIssued={refresh} onAuthError={handleAuthError} />
        <p className="gate-admin__hint">
          日数指定：発行から指定した日数（1〜365日）のあいだ使えます。永続：停止するまで使えます（入った人も30日ごとに入力し直し）。
          停止すると、そのパスワードで入っている人もすぐに使えなくなります。
        </p>
      </section>

      <section className="gate-admin__section">
        <h2>発行済みパスワード</h2>
        {passwords === null ? (
          <p className="settings-page__loading">読み込み中…</p>
        ) : (
          <DataTable
            columns={columns}
            rows={passwords}
            rowKey={(row) => row.id}
            rowClassName={(row) => (statusOf(row).tone === 'positive' ? undefined : 'gate-admin__row--off')}
            emptyMessage="まだ発行していません。発行すると、入口のパスワード入力が有効になります"
          />
        )}
      </section>

      <section className="gate-admin__section">
        <h2>アクセスログ</h2>
        <LogTable passwords={passwords || []} reloadKey={reloadKey} onAuthError={handleAuthError} />
      </section>
    </div>
  )
}
