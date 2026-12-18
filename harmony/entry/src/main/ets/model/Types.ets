// 与后端 schemas.py 一一对应的领域类型

export type Role = 'user' | 'admin' | 'super_admin';
export type ResourceType = 'classroom' | 'lab' | 'meeting_room' | 'equipment';
export type ReservationStatus = 'pending' | 'approved' | 'rejected' | 'cancelled' | 'waitlisted';
export type NotificationType = 'reservation_approved' | 'reservation_rejected' | 'waitlist_promoted' | 'reservation_expired' | 'system';

export interface User {
  id: number;
  name: string;
  username: string;
  role: Role;
  department: string;
  active: boolean;
}

export interface Resource {
  id: number;
  name: string;
  type: ResourceType;
  location: string;
  capacity: number;
  open_hour: number;
  close_hour: number;
  admin_id: number;
  department: string;
  enabled: boolean;
  busy_slots?: BusySlot[];
}

export interface BusySlot {
  start_ms: number;
  end_ms: number;
}

export interface Reservation {
  id: number;
  resource_id: number;
  resource_name: string;
  applicant_id: number;
  applicant_name: string;
  start_ms: number;
  end_ms: number;
  status: ReservationStatus;
  note: string;
  reason: string;
  created_at_ms: number;
  reviewed_by: number | null;
  reviewed_at_ms: number | null;
}

export interface Notification {
  id: number;
  type: NotificationType;
  title: string;
  content: string;
  related_id: number | null;
  is_read: boolean;
  created_at_ms: number;
}

export interface OccupancyItem {
  resource_id: number;
  resource_name: string;
  approved_hours: number;
  total_open_hours: number;
  occupancy_rate: number;
}

export interface StatsSummary {
  total_reservations: number;
  pending: number;
  approved: number;
  rejected: number;
  cancelled: number;
  waitlisted: number;
  active_users: number;
  window_days: number;
}

export interface Stats {
  summary: StatsSummary;
  occupancy: OccupancyItem[];
}

export interface Template {
  id: number;
  resource_id: number;
  weekday: number;
  start_minute: number;
  end_minute: number;
  note: string;
  enabled: boolean;
}

export interface LoginResult {
  access_token: string;
  user: User;
}

export class ApiError extends Error {
  code: string;
  status: number;
  constructor(code: string, message: string, status: number) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

export function statusText(status: ReservationStatus): string {
  switch (status) {
    case 'pending': return '待审批';
    case 'approved': return '已通过';
    case 'rejected': return '已驳回';
    case 'cancelled': return '已取消';
    case 'waitlisted': return '候补中';
    default: return '未知';
  }
}

export function typeText(type: ResourceType): string {
  switch (type) {
    case 'classroom': return '教室';
    case 'lab': return '实验室';
    case 'meeting_room': return '会议室';
    case 'equipment': return '设备';
    default: return '其他';
  }
}

export function weekdayText(weekday: number): string {
  const names: string[] = ['', '周一', '周二', '周三', '周四', '周五', '周六', '周日'];
  return names[weekday] ?? '未知';
}
