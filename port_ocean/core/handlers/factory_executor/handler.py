from port_ocean.core.handlers.factory_executor.models import FactoryExecutor


class FactoryExecutorHandler:
    """Optional hook of an integration that publishes a factory executor contract.

    Subclass it as the ``FactoryExecutorHandler`` of the integration class and
    set ``CONTRACT_CLASS``. Integrations that do not run as a factory executor
    leave it unset and publish nothing.
    """

    CONTRACT_CLASS: type[FactoryExecutor] | None = None

    @classmethod
    def contract(cls) -> FactoryExecutor | None:
        if cls.CONTRACT_CLASS is None:
            return None
        return cls.CONTRACT_CLASS()  # type: ignore[call-arg]

    @classmethod
    def instance(cls) -> FactoryExecutor | None:
        return cls.contract()
