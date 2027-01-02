"""No real service, generation, or model loading in these checks."""
from unittest import TestCase
from unittest.mock import Mock, call, patch

from aura import local_intake, watchdog
from aura.runner_health import require_ready


IDENTITY = dict(model='pilot:8b', digest='a'*64, size=123, ollama='fixture')
LOADED = dict(name=IDENTITY['model'], model=IDENTITY['model'], digest=IDENTITY['digest'])


class RunnerHealth(TestCase):
    def setUp(self):
        self.metadata = self.enterContext(patch.object(local_intake, '_metadata'))
        self.metadata.side_effect = self.read
        self.processes = {'models': [LOADED]}

    def read(self, path, model=None):
        if path == '/api/ps':
            if isinstance(self.processes, Exception):
                raise self.processes
            return self.processes
        return {
            '/api/tags': {'models': [dict(LOADED, size=123)]},
            '/api/show': {'details': {'format': 'gguf'},
                          'model_info': {'general.architecture': 'fixture'}},
            '/api/version': {'version': 'fixture'},
        }[path]

    def test_deadline_then_unhealthy_holds_next_until_recovery(self):
        deadline, reason = watchdog.due(watchdog.Limits(), start=0, heartbeat=413,
                                        last_frame=419, first_answer=65)
        self.assertEqual((deadline, reason), (420, 'TOTAL_DEADLINE'))
        dispatch = Mock()

        def next_request():
            require_ready(IDENTITY, recovering=reason in watchdog.TIMEOUTS)
            dispatch()

        for state in (ValueError('service unavailable'), {'models': []},
                      {'models': [dict(LOADED, digest='b'*64)]}):
            self.processes = state
            with self.assertRaises(ValueError):
                next_request()
            dispatch.assert_not_called()
        self.processes = {'models': [LOADED]}
        next_request()
        dispatch.assert_called_once_with()

    def test_fresh_server_can_start_cold_with_metadata_only(self):
        self.processes = {'models': []}
        require_ready(IDENTITY)
        self.assertEqual(self.metadata.call_args_list, [
            call('/api/tags'), call('/api/show', IDENTITY['model']),
            call('/api/version'), call('/api/ps')])

    def test_changed_server_or_approved_model(self):
        for change in (dict(ollama='other'), dict(size=5), dict(digest='b'*64)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                require_ready({**IDENTITY, **change})

    def test_bad_listing_or_remote_runner_even_on_fresh_server(self):
        for rows in (None, {}, [None], [LOADED, LOADED], [dict(LOADED, name='wrong')],
                     [dict(LOADED, model='wrong')], [dict(LOADED, remote=True)],
                     [dict(LOADED, remote_model='provider')], [dict(LOADED, remote_host='cloud')]):
            self.processes = {'models': rows}
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                require_ready(IDENTITY)
