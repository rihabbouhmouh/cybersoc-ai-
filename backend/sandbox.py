"""The sandbox (Step 7, agreement sections 1, 2 and 9): every approved action is SIMULATED and
recorded in this project's own database. It never opens a socket, calls a real firewall, identity
provider, ticketing system or any device. "sandbox" here does not mean a virtual machine per
device: it means the whole effect is computed and written down, nothing more.

One adapter per ActionType in the allowlist (contracts.models.ActionType / PARAMETER_MODELS).
Each adapter is a pure function: given the already-validated parameters, it returns one short,
human-readable line describing what it simulated. Deterministic and safe to run in CI or anywhere
else, because it never depends on anything outside its arguments.
"""
from typing import Protocol

from contracts.models import (
    ActionParameters,
    ActionType,
    AddToWatchlistParameters,
    BlockIpParameters,
    CreateTicketParameters,
    DisableAccountParameters,
    IsolateHostParameters,
)


class ActionExecutor(Protocol):
    def run(self, action_type: ActionType, parameters: ActionParameters) -> str:
        """Simulates the action and returns a short line describing what it did. May raise on an
        unexpected internal problem; it never raises "the device refused" or similar, because there
        is no real device to refuse anything."""
        ...


class UnknownActionType(ValueError):
    """action_type has no sandbox adapter. Should not happen in practice: the allowlist in
    contracts.models.ActionType and ActionProposal's own validator both reject any other
    action_type long before a proposal reaches this executor."""


def _block_ip_temporarily(parameters: BlockIpParameters) -> str:
    return f"[sandbox] Blocked {parameters.ip} for {parameters.duration_minutes} minute(s)"


def _isolate_host(parameters: IsolateHostParameters) -> str:
    return f"[sandbox] Isolated host {parameters.host_id} from the network"


def _disable_account(parameters: DisableAccountParameters) -> str:
    return f"[sandbox] Disabled account {parameters.account_id}"


def _create_ticket(parameters: CreateTicketParameters) -> str:
    return f"[sandbox] Created a {parameters.severity.value} ticket: {parameters.title}"


def _add_to_watchlist(parameters: AddToWatchlistParameters) -> str:
    return f"[sandbox] Added {parameters.ip} to the watchlist for {parameters.duration_days} day(s)"


_ADAPTERS = {
    ActionType.block_ip_temporarily: _block_ip_temporarily,
    ActionType.isolate_host: _isolate_host,
    ActionType.disable_account: _disable_account,
    ActionType.create_ticket: _create_ticket,
    ActionType.add_to_watchlist: _add_to_watchlist,
}


class SandboxExecutor:
    """The only ActionExecutor this project uses: every execution is `environment="sandbox"`
    (agreement section 9 is not negotiable at this layer). Nothing it does leaves this process."""

    def run(self, action_type: ActionType, parameters: ActionParameters) -> str:
        adapter = _ADAPTERS.get(action_type)
        if adapter is None:
            raise UnknownActionType(f"no sandbox adapter for {action_type!r}")
        return adapter(parameters)
