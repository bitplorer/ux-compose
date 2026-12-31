"""The same app as apps.nook.app, with the names that the tests of all examples use."""

from apps.nook.app import app as UX

asgi = app = UX.asgi
BUNDLE = UX.bundle
