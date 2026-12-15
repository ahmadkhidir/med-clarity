"""Error hierarchy for the evaluation harness."""


class HarnessError(Exception):
    """Base class for evaluation harness failures."""


class ManifestPinError(HarnessError):
    """Raised when the release manifest is missing or contains an unpinned model."""


class ManifestMismatchError(HarnessError):
    """Raised when a dataset or recorded run was evaluated against another manifest."""


class DatasetError(HarnessError):
    """Raised when an evaluation dataset is missing, malformed, or unsupported."""


class ProviderError(HarnessError):
    """Raised when a deterministic provider fixture is incomplete or invalid."""


class MetricError(HarnessError):
    """Raised when a case cannot be scored for its declared NFR metric."""


class ReporterError(HarnessError):
    """Raised when a result report cannot be written or read."""
