"""Framework exceptions. Infrastructure problems are kept separate from real test failures,
so retries can be applied to the former and never to the latter."""


class ChatQAError(Exception):
    """Base class for all framework errors."""


class ProfileError(ChatQAError):
    """A profile is missing, invalid or lacks something a test needs."""


class MissingInput(ProfileError):
    """The profile lacks a data file. Tests that need it are skipped, with the name of the file."""


class InfrastructureError(ChatQAError):
    """Browser, device, Appium or network trouble - not a bug in the chatbot."""


class BotReplyTimeout(ChatQAError):
    """The bot did not finish replying within the configured timeout."""


class UnsupportedOperation(ChatQAError):
    """The current platform/driver cannot do this (e.g. file upload over a pure API)."""


class DSLError(ChatQAError):
    """A YAML conversation test is invalid."""
