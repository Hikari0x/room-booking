// 时间格式化工具（北京时间 UTC+8）

const MS_PER_MIN: number = 60 * 1000;
const CST_OFFSET_MS: number = 8 * 60 * 60 * 1000;

export class TimeUtil {
  // 毫秒时间戳 -> "2026-12-18 09:00"，按北京时间
  static format(ms: number): string {
    const local = new Date(ms + CST_OFFSET_MS);
    const y = local.getUTCFullYear();
    const m = TimeUtil.pad(local.getUTCMonth() + 1);
    const d = (local.getUTCDate()).toString().padStart(2, '0');
    const hh = local.getUTCHours().toString().padStart(2, '0');
    const mm = local.getUTCMinutes().toString().padStart(2, '0');
    return `${y}-${m}-${d} ${hh}:${mm}`;
  }

  static formatDate(ms: number): string {
    const local = new Date(ms + CST_OFFSET_MS);
    const y = local.getUTCFullYear();
    const m = TimeUtil.pad(local.getUTCMonth() + 1);
    const d = local.getUTCDate().toString().padStart(2, '0');
    return `${y}-${m}-${d}`;
  }

  static formatHour(ms: number): string {
    const local = new Date(ms + CST_OFFSET_MS);
    const hh = local.getUTCHours().toString().padStart(2, '0');
    const mm = local.getUTCMinutes().toString().padStart(2, '0');
    return `${hh}:${mm}`;
  }

  static pad(n: number): string {
    return n < 10 ? '0' + n : n.toString();
  }

  // 时长文本
  static duration(startMs: number, endMs: number): string {
    const mins = Math.round((endMs - startMs) / MS_PER_MIN);
    const h = Math.floor(mins / 60);
    const m = mins % 60;
    if (h > 0 && m > 0) {
      return `${h}小时${m}分钟`;
    }
    if (h > 0) {
      return `${h}小时`;
    }
    return `${m}分钟`;
  }

  // 北京时间某天某小时 -> UTC 毫秒时间戳
  static beijingDayHourMs(daysAhead: number, hour: number): number {
    const now = new Date();
    const todayLocal = new Date(now.getTime() + CST_OFFSET_MS);
    const target = Date.UTC(
      todayLocal.getUTCFullYear(),
      todayLocal.getUTCMonth(),
      todayLocal.getUTCDate() + daysAhead,
      hour, 0, 0
    );
    return target - CST_OFFSET_MS;
  }

  // 毫秒时间戳 -> ISO8601（带 Z）
  static toIso(ms: number): string {
    return new Date(ms).toISOString();
  }
}
