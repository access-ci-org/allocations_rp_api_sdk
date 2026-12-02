"""The package version, read from the installed metadata, and the API version the SDK targets."""

from importlib.metadata import version

__version__ = version("allocations-rp-api-sdk")

API_VERSION = "0.1.0"
