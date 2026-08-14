class StripPrefixMiddleware:
    """
    Strips a known prefix (e.g. /services/mgc) from PATH_INFO and sets
    SCRIPT_NAME accordingly, so Django's URL resolver and URL generation
    both agree on where the app actually lives.
    """
    def __init__(self, app, prefix):
        self.app = app
        self.prefix = prefix.rstrip("/")

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "")

        if self.prefix and path.startswith(self.prefix):
            # Leave static-file requests fully intact — WhiteNoiseMiddleware
            # inside Django matches these against the full STATIC_URL,
            # which still includes the prefix.
            if path.startswith(self.prefix + "/static/"):
                return self.app(environ, start_response)

            environ["PATH_INFO"] = path[len(self.prefix):] or "/"
            environ["SCRIPT_NAME"] = self.prefix

        return self.app(environ, start_response)
