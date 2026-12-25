/**
 * 客户端上线配置：后端 API 根地址（上线时唯一需要修改的客户端文件）。
 * - 真机调试：改为电脑局域网 IP，如 http://192.168.1.10:8000
 * - 正式上线：改为已配置 HTTPS 反向代理的域名，如 https://api.booking.example.edu.cn
 * 修改后重新编译 HAP；后端 CORS_ORIGINS 须与前端访问域名一致。
 */
export const API_BASE_URL: string = 'http://127.0.0.1:8000';
