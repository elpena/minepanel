import os
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse


class BodyLimitMiddleware:
    """Bound request bodies, including chunked multipart data, before parser spooling."""

    def __init__(self, app, max_bytes=None):
        self.app = app
        if max_bytes is None:
            upload_mb = int(os.getenv('UPLOAD_MAX_MB', '1024'))
            max_bytes = (upload_mb + 10) * 1024**2
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        headers = dict(scope.get('headers', []))
        try:
            if int(headers.get(b'content-length', b'0')) > self.max_bytes:
                return await JSONResponse({'detail': 'Request body too large'}, status_code=413)(scope, receive, send)
        except ValueError:
            return await JSONResponse({'detail': 'Invalid Content-Length'}, status_code=400)(scope, receive, send)
        received = 0

        async def bounded_receive():
            nonlocal received
            message = await receive()
            if message['type'] == 'http.request':
                received += len(message.get('body', b''))
                if received > self.max_bytes:
                    raise HTTPException(413, 'Request body too large')
            return message

        await self.app(scope, bounded_receive, send)
