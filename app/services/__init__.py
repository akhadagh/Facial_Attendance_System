"""Business rules, kept apart from the web pages so they are easy to test and explain."""


class ServiceError(ValueError):
    """A rule was broken. The message is plain English and safe to show to the user."""
