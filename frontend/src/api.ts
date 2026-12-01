import { t } from './i18n';
export class ApiError extends Error {
  constructor(readonly status: number, message: string, readonly code?: string) {
    super(message);
  }
}

export async function api<T>(path: string, options: {
  method?: string;
  body?: object;
  csrf?: string;
} = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch('/api' + path, {
      method: options.method,
      headers: {
        ...(options.body && { 'Content-Type': 'application/json' }),
        ...(options.csrf && { 'X-CSRF-Token': options.csrf }),
      },
      body: options.body && JSON.stringify(options.body),
    });
  } catch {
    throw new Error(t('errors.connection'));
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    throw new ApiError(response.status, typeof detail === 'string' && detail !== 'Not Found'
      ? detail : t('errors.generic'), typeof data?.code === 'string' ? data.code : undefined);
  }
  return data as T;
}

export const errorText = (error: unknown) =>
  error instanceof Error ? error.message : t('errors.generic');
