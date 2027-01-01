"""Check the same integrated product after one trace-assisted source request."""
from aura import label84, manager, row88
from aura.dialogue import read
from aura.engineering import require
from tools.trial87 import RowTrial


class MeasuredRowTrial(RowTrial):
    policy = row88
    live_flag = 'confirmed-local-row88'

    def reference(self):
        trace = row88.measure()
        manager.dump(self.root / 'trace.json', trace)
        self.check_reference(trace)
        self.within()
        print('MEASURED', label84.compact(trace), flush=True)
        return trace

    def check_reference(self, plan):
        row88.check_trace(plan)
        row88.check_trace(read(self.root / 'trace.json'))
        require(not (self.root / 'calls/plan').exists(), 'unexpected prediction phase')

    def payload(self, slot, plan):
        require(slot == 'code', 'code only')
        self.check_reference(plan)
        return row88.request()

    def reserve(self, slot, elapsed, body, plan):
        require(slot == 'code', 'code only')
        self.check_reference(plan)
        return row88.reserve(self.rows, elapsed, body)
