"""Errors that map directly onto the API contract."""


class ApiError(Exception):
    status = 500
    code = "provider_error"
    default = "Something went wrong. Please try again."

    def __init__(self, message: str | None = None, status: int | None = None):
        self.message = message or self.default
        self.status = status or self.status
        super().__init__(self.message)


class NoSpeech(ApiError):
    status = 422
    code = "no_speech"
    default = "I couldn't hear any words. Please try again."


class SessionNotFound(ApiError):
    status = 404
    code = "session_not_found"
    default = "This session does not exist or has expired. Please start a new one."


class SessionPaused(ApiError):
    status = 409
    code = "session_paused"
    default = "The role-play is paused. Resume it when you are ready."


class SessionEnded(ApiError):
    status = 409
    code = "session_ended"
    default = "This session has ended. Please start a new one."


class BadAudio(ApiError):
    status = 400
    code = "bad_audio"
    default = "That recording could not be read. Please record it again."


class ProviderError(ApiError):
    status = 502
    code = "provider_error"
    default = "A speech or language service is not responding. Please try again."


class AccessCodeNeeded(ApiError):
    status = 401
    code = "access_code"
    default = "Please enter the access code you were given."


class RateLimited(ApiError):
    status = 429
    code = "rate_limited"
    default = "There have been too many requests from here. Please wait a minute and try again."


class TurnLimit(ApiError):
    status = 409
    code = "turn_limit"
    default = "This session has reached its last turn. End it to see your feedback."


class RetryUnavailable(ApiError):
    status = 409
    code = "retry_unavailable"
    default = "There is no moment to try again in this session."


class ContentBlocked(Exception):
    """The model declined to answer. Handled by the service, never shown."""
