import unittest
from unittest.mock import Mock

from stockfish_review import ChessReviewApp


class CaptureContinuityTests(unittest.TestCase):
    def make_app(self):
        app = object.__new__(ChessReviewApp)
        app.root = Mock()
        app.live_tracker = Mock()
        app.live_stream = Mock(closed=False)
        app.live_window = 1
        app.live_region = (0, 0, 800, 800)
        app.live_processing = None
        app.live_status_var = Mock()
        app.live_stream.drain.return_value = []
        app._stop_live_capture = Mock()
        return app

    def test_missing_frame_retries_without_stopping_or_resetting_board(self):
        app = self.make_app()
        tracker = app.live_tracker
        app.live_stream.latest.side_effect = TimeoutError('frame not ready')
        app._capture_live_tick()
        app._stop_live_capture.assert_not_called()
        self.assertIs(tracker, app.live_tracker)
        app.root.after.assert_called_once_with(180, app._capture_live_tick)

    def test_temporary_capture_error_retries(self):
        app = self.make_app()
        app.live_stream.latest.side_effect = OSError('temporary failure')
        app._capture_live_tick()
        app._stop_live_capture.assert_not_called()
        app.root.after.assert_called_once_with(180, app._capture_live_tick)

    def test_closed_source_stops_instead_of_retrying_forever(self):
        app = self.make_app()
        app.live_stream.closed = True
        app._capture_live_tick()
        app._stop_live_capture.assert_called_once()
