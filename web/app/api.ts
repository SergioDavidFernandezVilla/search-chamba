export const api = process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000'
const offline = 'No se pudo conectar. Comprueba la API local y vuelve a intentar.'
export function errorMessage(error: unknown) {
  return error instanceof Error && !(error instanceof TypeError) ? error.message : offline
}

export class ApiError extends Error {
  status: number
  code?: string
  constructor(status: number, message: string, code?: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export async function request<T = any>(
  path: string,
  method = 'GET',
  data?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  let res: Response
  try {
    res = await fetch(api + path, {
      method,
      signal,
      headers: method === 'GET' ? {} : { 'X-Chamba': '1', 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    })
  } catch (error) {
    if (signal?.aborted) throw error
    throw new ApiError(0, offline)
  }
  if (res.status === 204 || res.status === 205) return undefined as T
  let body
  try {
    body = await res.json()
  } catch {
    throw new ApiError(res.status, 'Respuesta inesperada de la API local (HTTP ' + res.status + ').')
  }
  if (!res.ok) {
    const detail = body?.detail
    throw new ApiError(
      res.status,
      typeof detail === 'string'
        ? detail
        : typeof detail?.message === 'string'
          ? detail.message
          : res.status === 422
            ? 'Revisa los datos e inténtalo de nuevo.'
            : 'Error de la API local (HTTP ' + res.status + ').',
      typeof detail?.code === 'string' ? detail.code : undefined,
    )
  }
  return body
}

export type RequestFn = typeof request

export async function downloadPDF(path: string, name: string) {
  const response = await fetch(api + path)
  if (!response.ok || !response.headers.get('content-type')?.startsWith('application/pdf')) {
    throw new ApiError(
      response.status,
      'No se pudo descargar el CV verificado (HTTP ' + response.status + ').',
    )
  }
  const header = response.headers.get('content-disposition') || ''
  const match = header.match(/filename="([^"]+)"/i)
  const link = document.createElement('a')
  link.href = URL.createObjectURL(await response.blob())
  link.download = match?.[1] || name
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 30000)
}
