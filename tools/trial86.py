"""Use the label repair queue and independent acceptance rules unchanged."""
from hashlib import sha256
from pathlib import Path

from aura import feedback86, feedback85, budget84
from aura.dialogue import read
from aura.engineering import require
from tools.trial85 import Trial


def check_control(path):
    """Require the actual previous trace and its rejected source before reopening."""
    path = Path(path)
    slot = path/'calls/d1'
    result = read(path/'result.json')
    request = (slot/'request.json').read_bytes()
    raw = (slot/'reply.json').read_bytes()
    prompt, generated, output = budget84.decode(raw)
    row = read(slot/'meter.json')
    require(result['arm'] == 'trace' and result['mode'] == 'LOCAL_OLLAMA'
            and result['status'] == 'BLOCKED' and result['rows'] == [row]
            and row['decision'] == 'PUBLIC_REJECT' and row['status'] == 'OK'
            and (row['prompt'], row['generated']) == (prompt, generated)
            and row['request_sha256'] == sha256(request).hexdigest()
            and row['reply_sha256'] == sha256(raw).hexdigest()
            and output == {'encode_rows.py': feedback85.baseline()['encode_rows.py']}
            and read(path/'drafts/d1/answer.json') == output
            and read(path/'drafts/d1/public.json') == dict(unchanged=True,
                errors=[feedback85.mismatch(feedback85.measure())])
            and feedback86.omit_sources(request) == feedback86.request('fresh'),
            'historical comparison unavailable')


class FreshTrial(Trial):
    policy = feedback86
    live_flag = 'confirmed-local-feedback86'

    def repair(self):
        check_control(self.prior.parent/'control')
        super().repair()
