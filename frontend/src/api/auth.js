import client from './client'

export async function login(email, password, portal) {
  const { data } = await client.post('/auth/login/', { email, password, portal })
  return data
}

export async function fetchMe() {
  const { data } = await client.get('/auth/me/')
  return data
}

export async function updateLanguage(language) {
  const { data } = await client.patch('/auth/me/', { language })
  return data
}

export async function updateSelfAccount(payload) {
  const { data } = await client.patch('/auth/me/account/', payload)
  return data
}

export async function fetchGateStatus() {
  const { data } = await client.get('/auth/gate/status/')
  return data
}

export async function leaveGate() {
  await client.post('/auth/gate/leave/')
}

export async function verifyGatePassword(password) {
  const { data } = await client.post('/auth/gate/verify/', { password })
  return data
}
