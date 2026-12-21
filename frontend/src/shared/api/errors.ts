export class ApiError extends Error {
  status: number;
  code: string;
  fields: unknown[] | null;

  constructor(status: number, code: string, message: string, fields: unknown[] | null = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.fields = fields;
  }
}