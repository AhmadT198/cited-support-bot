"""Where Vercel starts the service. vercel.json sends every path here."""

from bot.app import app

__all__ = ["app"]
