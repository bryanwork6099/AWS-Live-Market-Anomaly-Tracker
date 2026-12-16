import { useEffect, useState, type ReactNode } from 'react'
import {
  getCurrentUser,
  signInWithRedirect,
  signOut,
} from 'aws-amplify/auth'

type AuthStatus = 'checking' | 'signed-out' | 'signed-in'

function AuthGate({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>('checking')
  const [username, setUsername] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true

    async function checkSession() {
      try {
        const user = await getCurrentUser()

        if (active) {
          setUsername(user.signInDetails?.loginId ?? user.username)
          setStatus('signed-in')
        }
      } catch {
        if (active) {
          setStatus('signed-out')
        }
      }
    }

    void checkSession()

    return () => {
      active = false
    }
  }, [])

  async function handleSignIn() {
    setBusy(true)
    setError('')

    try {
      await signInWithRedirect()
    } catch {
      setError('Unable to start sign-in. Please try again.')
      setBusy(false)
    }
  }

  async function handleSignOut() {
    setBusy(true)
    setError('')

    try {
      await signOut()
      setUsername('')
      setStatus('signed-out')
    } catch {
      setError('Sign-out failed. Please try again.')
      setBusy(false)
    }
  }

  if (status === 'checking') {
    return (
      <div className="auth-screen">
        <p>Checking secure session...</p>
      </div>
    )
  }

  if (status === 'signed-out') {
    return (
      <main className="auth-screen">
        <section className="auth-card">
          <div className="brand-mark">M</div>
          <h1>MARKET INTEL</h1>
          <p>Secure access to the Live Market Anomaly Tracker.</p>

          {error && <p role="alert">{error}</p>}

          <button
            type="button"
            onClick={handleSignIn}
            disabled={busy}
          >
            {busy ? 'Redirecting...' : 'Sign in with Cognito'}
          </button>
        </section>
      </main>
    )
  }

  return (
    <>
      <div className="auth-session-bar">
        <span>Signed in: {username}</span>
        <button
          type="button"
          onClick={handleSignOut}
          disabled={busy}
        >
          {busy ? 'Signing out...' : 'Sign out'}
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      {children}
    </>
  )
}

export default AuthGate
