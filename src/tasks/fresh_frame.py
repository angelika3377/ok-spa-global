"""Fresh decision frames for the combat trigger tasks.

ok-script's trigger executor calls ``run()`` with the frame cached at the start
of its cycle.  Reusing that cache for a second decision - most importantly
right after a dodge/resolve prompt was answered - can turn one old screenshot
into two apparent confirmations.  These tasks therefore ask the executor for a
new capture each time they inspect the screen.

The mixin overrides the ``frame`` property only.  Existing tests that replace
``frame`` with a PropertyMock, and callers that assign an explicit frame, keep
working unchanged; a failed capture returns ``None`` so the tasks follow their
existing no-frame / release-input paths.
"""
from __future__ import annotations


class FreshFrameMixin:
    """Expose ``frame`` as a newly captured frame with a bounded wait."""

    # Long enough for a healthy WGC request, short enough that a stalled or
    # disconnected capture cannot keep a combat input held until a 6 s timeout.
    decision_frame_timeout = 1.0

    @property
    def frame(self):
        executor = getattr(self, "executor", None)
        if executor is None:
            return None
        return executor.next_frame(time_out=self.decision_frame_timeout)
