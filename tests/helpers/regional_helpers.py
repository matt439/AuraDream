"""Synthetic regional-compilation block and transformer stubs."""
from __future__ import annotations

ARGS = {"backend": "inductor", "fullgraph": True, "dynamic": False, "mode": "default"}


class FluxTransformerBlock:
    def __init__(self, failure=None):
        self._compiled_call_impl = None
        self.calls = []
        self.failure = failure

    def compile(self, **kwargs):
        self.calls.append(kwargs)
        self._compiled_call_impl = object()
        if self.failure is not None:
            raise self.failure


class FluxSingleTransformerBlock(FluxTransformerBlock):
    pass


class FluxTransformer2DModel:
    _repeated_blocks = ["FluxTransformerBlock", "FluxSingleTransformerBlock"]

    def __init__(self, blocks=None):
        self.blocks = blocks if blocks is not None else [
            FluxTransformerBlock(), FluxTransformerBlock(), FluxSingleTransformerBlock(),
        ]
        self.calls = []

    def modules(self):
        yield self
        yield object()  # Surrounding Python/other module kinds stay eager.
        yield from self.blocks

    def compile_repeated_blocks(self, **kwargs):
        self.calls.append(kwargs)
        # Match the installed library's sequential, in-place registration.
        for block in self.modules():
            if type(block).__name__ in self._repeated_blocks:
                block.compile(**kwargs)
