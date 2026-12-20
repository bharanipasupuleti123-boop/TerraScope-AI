from typing import Any


_CREDENTIAL_ERRORS = {
    "NoCredentialsError",
    "PartialCredentialsError",
    "CredentialRetrievalError",
    "TokenRetrievalError",
}
_NETWORK_ERRORS = {
    "EndpointConnectionError",
    "ConnectTimeoutError",
    "ReadTimeoutError",
    "ConnectionClosedError",
}


def aws_error_message(error: Exception, service_name: str) -> str:
    """Convert SDK exceptions into useful messages without returning SDK internals."""
    exception_name = type(error).__name__
    if exception_name in _CREDENTIAL_ERRORS:
        return (
            "AWS credentials were not found. Configure the standard AWS credential "
            "provider chain or attach an IAM role to the deployed workload."
        )
    if exception_name in _NETWORK_ERRORS:
        return f"{service_name} could not be reached. Check the AWS region and network."

    response: Any = getattr(error, "response", None)
    if isinstance(response, dict):
        service_error = response.get("Error")
        error_code = service_error.get("Code") if isinstance(service_error, dict) else None
        if error_code in {"AccessDenied", "AccessDeniedException", "UnauthorizedOperation"}:
            return (
                f"The configured IAM identity cannot access {service_name}. "
                "Check its least-privilege permissions."
            )
        if error_code in {
            "ResourceNotFoundException",
            "ResourceNotFound",
            "NoSuchBucket",
            "NotFound",
        }:
            return f"The configured {service_name} resource was not found. Check its name and region."
        if error_code == "ValidationException":
            return (
                f"The configured {service_name} resource does not match the expected "
                "key or index schema."
            )

    return (
        f"{service_name} failed. Check the configured resource, AWS region, IAM "
        "permissions, and backend logs."
    )
