class QaArtifactError(Exception):
    pass


class EmptyFileError(QaArtifactError):
    pass


class InvalidJsonError(QaArtifactError):
    pass


class MissingMetadataError(QaArtifactError):
    pass


class MissingTestCasesError(QaArtifactError):
    pass


class MissingFieldError(QaArtifactError):
    pass


class InvalidTesterAssignmentError(QaArtifactError):
    pass
