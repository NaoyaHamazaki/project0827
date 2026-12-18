import { useEffect, useState } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import Layout from './components/Layout'
import ProtectedRoute from './components/ProtectedRoute'
import GatePage from './pages/GatePage'
import LoginPage from './pages/LoginPage'
import ScanPage from './pages/ScanPage'
import MembersPage from './pages/MembersPage'
import LogsPage from './pages/LogsPage'
import SecurityCardsPage from './pages/SecurityCardsPage'
import SettingsPage from './pages/SettingsPage'
import SecurityInfoPage from './pages/SecurityInfoPage'
import MyHistoryPage from './pages/MyHistoryPage'
import ChatPage from './pages/ChatPage'
import PlaceholderPage from './pages/PlaceholderPage'
import ReceptionSettingsPage from './pages/ReceptionSettingsPage'
import ChatSettingsPage from './pages/ChatSettingsPage'
import MeetingRoomBookingPage from './pages/MeetingRoomBookingPage'
import MeetingRoomStatusPage from './pages/MeetingRoomStatusPage'
import MeetingRoomSettingsPage from './pages/MeetingRoomSettingsPage'
import FloorPlanPage from './pages/FloorPlanPage'
import OrderPage from './pages/OrderPage'
import OrderListPage from './pages/OrderListPage'
import OrderMenuSettingsPage from './pages/OrderMenuSettingsPage'
import TopPage from './pages/TopPage'
import SettingsAccountPage from './pages/SettingsAccountPage'
import TableInfoPage from './pages/TableInfoPage'
import AnnouncementsPage from './pages/AnnouncementsPage'
import MemberCreatePage from './pages/MemberCreatePage'
import MemberInsightsPage from './pages/MemberInsightsPage'
import RegisterPage from './pages/RegisterPage'
import MasterSitesPage from './pages/MasterSitesPage'
import MasterGatePage from './pages/MasterGatePage'
import MyMembersPage from './pages/MyMembersPage'
import { fetchGateStatus, leaveGate } from './api/auth'
import { setTokens } from './api/client'
import { loginPathForLastPortal } from './context/AuthContext'

// 入口パスワードを通ったあとに開くページ。招待からの登録はそのページへ戻し、
// それ以外は（直前に使っていた）ログイン画面へ進める
function destinationAfterGate(from) {
  if (from?.startsWith('/register/')) return from
  if (from === '/staff/login' || from === '/login') return from
  return loginPathForLastPortal()
}

export default function App() {
  const location = useLocation()
  // checking: 確認中 / disabled: ゲート無効（パスワード未発行） / required: 未通過 / passed: 通過済み
  const [gateState, setGateState] = useState('checking')

  // ゲートを通ったかどうかはサーバーの Cookie で判定する（ブラウザ側には持たない）
  useEffect(() => {
    if (gateState !== 'checking') return
    fetchGateStatus()
      .then(({ enabled, passed }) => setGateState(!enabled ? 'disabled' : passed ? 'passed' : 'required'))
      .catch(() => setGateState('passed'))
  }, [gateState])

  // 使っている途中でパスワードの期限が切れた・停止されたら、ゲートのページに戻す
  useEffect(() => {
    const onRequired = () => setGateState('required')
    window.addEventListener('demo-gate-required', onRequired)
    return () => window.removeEventListener('demo-gate-required', onRequired)
  }, [])

  // ログイン画面の「入口に戻る」。通過の記録（Cookie）を消して入口のページへ移す
  const handleLeaveGate = async () => {
    try {
      await leaveGate()
    } finally {
      setGateState('required')
    }
  }

  if (gateState === 'checking') return null

  if (location.pathname === '/gate') {
    if (gateState === 'disabled') return <Navigate to={loginPathForLastPortal()} replace />
    const from = location.state?.from
    // 通過したら、前に使っていた人のログイン状態は消して必ずログイン画面から入ってもらう。
    // 画面ごと読み直してログイン情報の読み込みもやり直す
    const handlePassed = () => {
      setTokens(null)
      window.location.replace(destinationAfterGate(from))
    }
    return <GatePage onPassed={handlePassed} />
  }

  // 入口パスワードを通っていなければ、どのページを開いても入口のページへ移す
  if (gateState === 'required') {
    return <Navigate to="/gate" replace state={{ from: location.pathname }} />
  }

  return (
    <Routes>
      <Route path="/login" element={<LoginPage portal="member" />} />
      <Route
        path="/staff/login"
        element={<LoginPage portal="staff" onLeaveGate={gateState === 'passed' ? handleLeaveGate : undefined} />}
      />
      <Route path="/register/:token" element={<RegisterPage />} />
      <Route
        element={
          <ProtectedRoute>
            <Layout />
          </ProtectedRoute>
        }
      >
        <Route path="/" element={<ScanPage />} />
        <Route path="/my-history" element={<MyHistoryPage />} />
        <Route path="/chat" element={<ChatPage />} />
        <Route
          path="/top"
          element={<TopPage />}
        />
        <Route
          path="/members"
          element={
            <ProtectedRoute adminOnly>
              <MembersPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/members/new"
          element={
            <ProtectedRoute adminOnly>
              <MemberCreatePage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/members/insights"
          element={
            <ProtectedRoute adminOnly>
              <MemberInsightsPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/logs"
          element={
            <ProtectedRoute adminOnly>
              <LogsPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/security-cards"
          element={
            <ProtectedRoute adminOnly>
              <SecurityCardsPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/settings"
          element={
            <ProtectedRoute adminOnly>
              <SettingsPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/settings/account"
          element={
            <ProtectedRoute adminOnly>
              <SettingsAccountPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/settings/debug-tables"
          element={
            <ProtectedRoute adminOnly>
              <TableInfoPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/announcements"
          element={
            <ProtectedRoute adminOnly>
              <AnnouncementsPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/security-info"
          element={
            <ProtectedRoute adminOnly>
              <SecurityInfoPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/reception-settings"
          element={
            <ProtectedRoute adminOnly>
              <ReceptionSettingsPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/chat-settings"
          element={
            <ProtectedRoute adminOnly>
              <ChatSettingsPage />
            </ProtectedRoute>
          }
        />
        <Route path="/meeting-rooms/book" element={<MeetingRoomBookingPage />} />
        <Route
          path="/meeting-rooms/status"
          element={
            <ProtectedRoute adminOnly>
              <MeetingRoomStatusPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/meeting-rooms/settings"
          element={
            <ProtectedRoute adminOnly>
              <MeetingRoomSettingsPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/meeting-rooms/settings/floor-plan"
          element={
            <ProtectedRoute adminOnly>
              <FloorPlanPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/orders"
          element={
            <ProtectedRoute adminOnly>
              <OrderListPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/orders/menu-settings"
          element={
            <ProtectedRoute adminOnly>
              <OrderMenuSettingsPage />
            </ProtectedRoute>
          }
        />
        <Route path="/orders/new" element={<OrderPage />} />
        <Route
          path="/master/sites"
          element={
            <ProtectedRoute adminOnly>
              <MasterSitesPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/master/gate"
          element={
            <ProtectedRoute adminOnly>
              <MasterGatePage />
            </ProtectedRoute>
          }
        />
        <Route path="/my-members" element={<MyMembersPage />} />
        <Route path="/account-settings" element={<PlaceholderPage title="設定" />} />
      </Route>
    </Routes>
  )
}
