import { useState } from 'react'
import { KeyRound } from 'lucide-react'
import { verifyGatePassword } from '../api/auth'
import './LoginPage.css'

const ERROR_MESSAGES = {
  invalid: 'パスワードが正しくありません。',
  expired: 'このパスワードは有効期限が切れたか、停止されています。発行元にお問い合わせください。',
  locked: '入力の失敗が続いたため、しばらく入力できません。15分ほど待ってからお試しください。',
}

export default function GatePage({ onPassed }) {
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)

  const handleSubmit = async (event) => {
    event.preventDefault()
    setError('')
    setIsSubmitting(true)
    try {
      await verifyGatePassword(password)
      onPassed()
    } catch (err) {
      setError(ERROR_MESSAGES[err.response?.data?.reason] || 'パスワードを確認できませんでした。時間をおいてお試しください。')
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <div className="login">
      <form className="login__card" onSubmit={handleSubmit}>
        <h1 className="login__title">受付・入退室管理システム</h1>
        <p className="login__subtitle">デモ公開中のため、パスワードを入力してください</p>

        <div className="field">
          <label htmlFor="gate-password">パスワード</label>
          <input
            id="gate-password"
            type="password"
            autoComplete="off"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
            autoFocus
          />
        </div>

        {error && <p className="login__error">{error}</p>}

        <button type="submit" className="btn btn-primary login__submit" disabled={isSubmitting}>
          <KeyRound size={16} />
          {isSubmitting ? '確認中…' : '進む'}
        </button>
      </form>
    </div>
  )
}
