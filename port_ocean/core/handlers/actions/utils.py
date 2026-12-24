from __future__ import annotations

from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun
from port_ocean.exceptions.execution_manager import ActionExecutionError
from port_ocean.utils.aes_gcm import decrypt_aes256_gcm
from port_ocean.utils.misc import get_spec_file


def _decrypt_run_access_token(run: IntegrationRun) -> str:
    if not isinstance(run, WorkflowNodeRun) or not run.port_access_token:
        raise ActionExecutionError(
            "portAccessToken is required when decrypting a run access token"
        )

    try:
        return decrypt_aes256_gcm(
            ocean.config.port.client_secret, run.port_access_token
        )
    except Exception as error:
        raise ActionExecutionError(
            "Failed to decrypt portAccessToken (org clientSecret mismatch?)"
        ) from error


def _allowed_execution_identities(action_type: str) -> list[str]:
    spec = get_spec_file()
    actions = spec.get("actions") if isinstance(spec, dict) else None
    for action in actions or []:
        if isinstance(action, dict) and action.get("name") == action_type:
            allowed = action.get("allowedExecutionIdentities") or []
            return [item for item in allowed if isinstance(item, str)]
    for executor in ocean.integration.action_executors:
        if executor.ACTION_NAME == action_type:
            return list(executor.ACTION_EXECUTION_IDENTITIES)
    return []


def get_run_access_token(run: IntegrationRun) -> str | None:
    """Decrypt portAccessToken when the run has an execution identity.

    No executionIdentity → None.
    Identity present but invalid / missing token → ActionExecutionError.
    """
    if not isinstance(run, WorkflowNodeRun) or run.execution_identity is None:
        return None

    identity = run.execution_identity
    allowed = _allowed_execution_identities(run.action_type)
    if identity.type not in allowed:
        raise ActionExecutionError(
            f'executionIdentity type "{identity.type}" is not allowed for'
            f" {run.action_type}"
        )

    return _decrypt_run_access_token(run)


def decrypt_encrypted_execution_properties(run: IntegrationRun) -> None:
    """Decrypt AES-GCM execution property leaves listed in ``encryptedProperties``.

    Port seals sensitive workflow-node action inputs with the org client secret and
    returns their names in ``encryptedProperties`` on claim. Mutates
    ``integrationActionExecutionProperties`` in place.
    """
    if not isinstance(run, WorkflowNodeRun) or not run.encrypted_properties:
        return

    props = run.integration_config.integrationActionExecutionProperties
    secret = ocean.config.port.client_secret
    for key in run.encrypted_properties:
        value = props.get(key)
        if value is None:
            continue
        if not isinstance(value, str):
            raise ActionExecutionError(
                f'Encrypted property "{key}" must be a string ciphertext,'
                f" got {type(value).__name__}"
            )
        try:
            props[key] = decrypt_aes256_gcm(secret, value)
        except Exception as error:
            raise ActionExecutionError(
                f'Failed to decrypt execution property "{key}"'
                " (org clientSecret mismatch?)"
            ) from error
