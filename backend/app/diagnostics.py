import httpx
def error_code(exc):
    if isinstance(exc,httpx.HTTPStatusError):
        code=exc.response.status_code
        return {401:"provider_auth",403:"provider_forbidden",429:"provider_quota",400:"provider_parameters",404:"provider_endpoint",413:"provider_size"}.get(code,"provider_http_error")
    if isinstance(exc,httpx.TimeoutException):return "provider_timeout"
    if isinstance(exc,httpx.RequestError):return "provider_network"
    if isinstance(exc,FileNotFoundError):return "reference_missing"
    if isinstance(exc,(ValueError,KeyError)):return "invalid_result"
    return "generation_failed"
