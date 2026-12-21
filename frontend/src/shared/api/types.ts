export interface ErrorField {
  loc?: string;
  msg?: string;
  [key: string]: unknown;
}

export interface ErrorDetail {
  code: string;
  message: string;
  fields: ErrorField[] | null;
}

export interface ResponseMeta {
  version: string;
  request_id: string;
  timestamp: string;
}

export interface ApiEnvelope<T> {
  success: boolean;
  data: T | null;
  error: ErrorDetail | null;
  meta: ResponseMeta;
}