import errno, logging, socket, ssl, secrets
import httpx
log=logging.getLogger("imagine.diagnostics")
class ProviderError(ValueError):
    def __init__(self,code):
        self.code=code
        super().__init__(code)
MESSAGES={
 "provider_auth":"上游认证失败：检查 API Key / Token",
 "provider_forbidden":"上游拒绝访问：检查权限",
 "provider_quota":"上游限流或额度不足",
 "provider_parameters":"上游拒绝请求参数",
 "provider_endpoint":"上游接口不存在：检查 Base URL 与 /v1 路径",
 "provider_size":"请求内容过大",
 "provider_http_error":"上游返回 HTTP 错误",
 "provider_unavailable":"上游服务暂时不可用（503）",
 "provider_redirect":"上游重定向：请配置最终 HTTPS 地址",
 "provider_timeout":"上游请求超时",
 "provider_dns":"VPS 无法解析服务商域名",
 "provider_tls":"TLS 证书验证或握手失败",
 "provider_refused":"上游拒绝 TCP 连接",
 "provider_unreachable":"VPS 无法连接上游网络",
 "provider_network":"上游网络连接失败",
 "provider_url":"Base URL 不合法：仅支持公开 HTTPS 地址与默认 443 端口",
 "provider_private_address":"域名解析到非公网 IP，连接被拒绝",
 "provider_secret":"Token 解密失败：检查 provider.key",
 "provider_not_found":"本地服务商不存在",
 "provider_invalid_json":"上游未返回有效 JSON：检查是否填写了 API 地址",
 "provider_model_schema":"上游模型列表不符合 OpenAI data[].id 格式",
 "reference_missing":"参考图不存在",
 "invalid_result":"上游图片结果格式异常",
 "storage_failed":"本地存储失败：检查磁盘容量与权限",
 "generation_failed":"服务商调用异常",
}
def error_code(exc):
    if isinstance(exc,ProviderError):return exc.code
    if isinstance(exc,httpx.HTTPStatusError):
        code=exc.response.status_code
        if 300<=code<400:return "provider_redirect"
        return {401:"provider_auth",403:"provider_forbidden",429:"provider_quota",400:"provider_parameters",422:"provider_parameters",404:"provider_endpoint",413:"provider_size",503:"provider_unavailable"}.get(code,"provider_http_error")
    if isinstance(exc,httpx.TimeoutException):return "provider_timeout"
    cause=exc
    seen=set()
    while cause is not None and id(cause) not in seen:
        seen.add(id(cause))
        if isinstance(cause,socket.gaierror):return "provider_dns"
        if isinstance(cause,ssl.SSLError):return "provider_tls"
        if isinstance(cause,OSError) and cause.errno==errno.ECONNREFUSED:return "provider_refused"
        if isinstance(cause,OSError) and cause.errno in (errno.ENETUNREACH,errno.EHOSTUNREACH):return "provider_unreachable"
        cause=cause.__cause__ or cause.__context__
    if isinstance(exc,httpx.RequestError):return "provider_network"
    if isinstance(exc,FileNotFoundError):return "reference_missing"
    if isinstance(exc,OSError) and exc.errno in (errno.ENOSPC,errno.EACCES,errno.EROFS):return "storage_failed"
    if isinstance(exc,(ValueError,KeyError,TypeError)):return "invalid_result"
    return "generation_failed"
UPSTREAM_CODES={"invalid_api_key","invalid_hf_token","hf_token_invalid","invalid_parameters","invalid_image","invalid_image_count","unsupported_edit","model_not_found","insufficient_quota","rate_limit_exceeded","upstream_failed","upstream_timeout","quota_exceeded","hf_quota_unavailable","invalid_request_error","content_policy_violation","server_error"}
def diagnostic(exc,phase,task_id=None):
    code=error_code(exc)
    status=None
    upstream=None
    if isinstance(exc,httpx.HTTPStatusError):
        status=exc.response.status_code
        try:
            if len(exc.response.content)<=65536:
                body=exc.response.json()
                err=body.get("error",body.get("detail",{})) if isinstance(body,dict) else {}
                value=err.get("code") if isinstance(err,dict) else None
                if isinstance(value,str) and value in UPSTREAM_CODES:upstream=value
        except Exception:pass
    trace=secrets.token_hex(6)
    result={"code":code,"message":MESSAGES.get(code,MESSAGES["generation_failed"]),"phase":phase,"upstream_status":status,"upstream_code":upstream,"trace_id":trace}
    log.warning("provider_failure trace=%s phase=%s task=%s code=%s upstream_status=%s upstream_code=%s exception=%s",trace,phase,task_id or "-",code,status,upstream,type(exc).__name__)
    return result
