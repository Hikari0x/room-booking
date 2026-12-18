import { http } from '@kit.NetworkKit';
import { BusinessError } from '@kit.BasicServicesKit';
import { session } from '../model/Session';
import {
  ApiError, LoginResult, Notification, Reservation, ReservationStatus, Resource, ResourceType,
  Stats, Template
} from '../model/Types';

interface ApiErrorBody {
  code: string;
  message: string;
}

interface ApiEnvelope {
  error?: ApiErrorBody;
}

interface LoginBody {
  username: string;
  password: string;
}

interface CreateReservationBody {
  resource_id: number;
  start_at: string;
  end_at: string;
  note: string;
  allow_waitlist: boolean;
}

interface DecisionBody {
  reason: string;
}

interface TemplateBody {
  resource_id: number;
  weekday: number;
  start_minute: number;
  end_minute: number;
  note: string;
}

function handleResponse(code: number, body: Object): Object {
  if (code >= 200 && code < 300) {
    return body;
  }
  const env = body as ApiEnvelope;
  if (env.error !== undefined) {
    throw new ApiError(env.error.code, env.error.message, code);
  }
  throw new ApiError('HTTP_ERROR', `请求失败 (${code})`, code);
}

async function request(
  method: http.RequestMethod,
  path: string,
  body?: Object,
  withAuth: boolean = true
): Promise<Object> {
  const url = session.baseUrl + path;
  const header: Record<string, string> = { 'Content-Type': 'application/json' };
  if (withAuth && session.token.length > 0) {
    header['Authorization'] = 'Bearer ' + session.token;
  }
  const options: http.HttpRequestOptions = {
    method: method,
    header: header,
    expectDataType: http.HttpDataType.STRING,
    connectTimeout: 10000,
    readTimeout: 10000
  };
  if (body !== undefined) {
    options.extraData = JSON.stringify(body);
  }
  const httpRequest = http.createHttp();
  try {
    const response: http.HttpResponse = await httpRequest.request(url, options);
    let parsed: Object = new Object();
    const text = response.result as string;
    if (text !== undefined && text.length > 0) {
      parsed = JSON.parse(text) as Object;
    }
    return handleResponse(response.responseCode, parsed);
  } catch (e) {
    if (e instanceof ApiError) {
      throw e;
    }
    const err = e as BusinessError;
    throw new ApiError('NETWORK_ERROR', `无法连接服务器：${err.message ?? '未知错误'}`, 0);
  } finally {
    httpRequest.destroy();
  }
}

export class Api {
  static async login(username: string, password: string): Promise<LoginResult> {
    const body: LoginBody = { username: username, password: password };
    const result = await request(http.RequestMethod.POST, '/auth/login', body, false);
    return result as LoginResult;
  }

  static async listResources(type?: ResourceType, keyword?: string): Promise<Resource[]> {
    let path = '/resources';
    const params: string[] = [];
    if (type !== undefined) {
      params.push('type=' + encodeURIComponent(type));
    }
    if (keyword !== undefined && keyword.length > 0) {
      params.push('keyword=' + encodeURIComponent(keyword));
    }
    if (params.length > 0) {
      path += '?' + params.join('&');
    }
    const result = await request(http.RequestMethod.GET, path);
    return result as Resource[];
  }

  static async getResource(id: number): Promise<Resource> {
    const result = await request(http.RequestMethod.GET, `/resources/${id}`);
    return result as Resource;
  }

  static async createReservation(
    resourceId: number, startIso: string, endIso: string, note: string, allowWaitlist: boolean = false
  ): Promise<Reservation> {
    const body: CreateReservationBody = {
      resource_id: resourceId,
      start_at: startIso,
      end_at: endIso,
      note: note,
      allow_waitlist: allowWaitlist
    };
    const result = await request(http.RequestMethod.POST, '/reservations', body);
    return result as Reservation;
  }

  static async myReservations(status?: ReservationStatus): Promise<Reservation[]> {
    let path = '/reservations/mine';
    if (status !== undefined) {
      path += '?status=' + encodeURIComponent(status);
    }
    const result = await request(http.RequestMethod.GET, path);
    return result as Reservation[];
  }

  static async listApprovals(status?: ReservationStatus): Promise<Reservation[]> {
    let path = '/approvals/history';
    if (status === 'pending') {
      path = '/approvals/pending';
    }
    const result = await request(http.RequestMethod.GET, path);
    if (status === undefined || status === 'pending') {
      return result as Reservation[];
    }
    const all = result as Reservation[];
    return all.filter((r: Reservation) => r.status === status);
  }

  static async approve(id: number): Promise<Reservation> {
    const body: DecisionBody = { reason: '' };
    const result = await request(
      http.RequestMethod.POST, `/approvals/${id}/approve`, body
    );
    return result as Reservation;
  }

  static async reject(id: number, reason: string): Promise<Reservation> {
    const body: DecisionBody = { reason: reason };
    const result = await request(
      http.RequestMethod.POST, `/approvals/${id}/reject`, body
    );
    return result as Reservation;
  }

  static async cancelReservation(id: number): Promise<Reservation> {
    const result = await request(http.RequestMethod.POST, `/reservations/${id}/cancel`);
    return result as Reservation;
  }

  // ---------------- 通知 ----------------

  static async notifications(unreadOnly: boolean = false): Promise<Notification[]> {
    const path = unreadOnly ? '/notifications?unread_only=true' : '/notifications';
    const result = await request(http.RequestMethod.GET, path);
    return result as Notification[];
  }

  static async unreadCount(): Promise<number> {
    const result = await request(http.RequestMethod.GET, '/notifications/unread-count');
    const body = result as Record<string, number>;
    return body['count'];
  }

  static async markNotificationRead(id: number): Promise<Notification> {
    const result = await request(http.RequestMethod.POST, `/notifications/${id}/read`);
    return result as Notification;
  }

  static async markAllNotificationsRead(): Promise<number> {
    const result = await request(http.RequestMethod.POST, '/notifications/read-all');
    const body = result as Record<string, number>;
    return body['marked'];
  }

  // ---------------- 统计与报表 ----------------

  static async stats(windowDays: number = 30): Promise<Stats> {
    const result = await request(http.RequestMethod.GET, `/stats?window_days=${windowDays}`);
    return result as Stats;
  }

  // ---------------- 周期模板 ----------------

  static async templates(): Promise<Template[]> {
    const result = await request(http.RequestMethod.GET, '/templates');
    return result as Template[];
  }

  static async createTemplate(
    resourceId: number, weekday: number, startMinute: number, endMinute: number, note: string
  ): Promise<Template> {
    const body: TemplateBody = {
      resource_id: resourceId,
      weekday: weekday,
      start_minute: startMinute,
      end_minute: endMinute,
      note: note
    };
    const result = await request(http.RequestMethod.POST, '/templates', body);
    return result as Template;
  }

  static async deleteTemplate(id: number): Promise<void> {
    await request(http.RequestMethod.DELETE, `/templates/${id}`);
  }
}
