"""The manager model supplies untrusted suggestions through simulated transports."""
from copy import deepcopy
import json
import os
import time
import unittest
from unittest.mock import patch

from aura import providers
from aura.coaching_model import advise, limits, validate_decision


PROFILE = dict(kind='ollama', model='test-model', timeout=600, max_tokens=4096)
CONTEXT = dict(goal='Review capture quality.', manager='engineering-1', task='b',
               module='capture_limits', engineer='engineer-b', risk='elevated',
               checks=['Check both types.', 'Reject negative limits.'], handoffs={},
               outputs=['limits'], stage='AWAITING_PICKUP', allowed_actions=['guide','ask'],
               question=None, answer=None, progress={})
GUIDE = dict(action='guide', message='Check types before comparing magnitudes.',
             steps=[dict(do='Check exact integer types for both values.', check=1),
                    dict(do='Reject a negative value in either position.', check=2)])


def response(data, **kwargs):
    text = data if isinstance(data,str) else json.dumps(data)
    reply = dict(model='test-model', done=True, done_reason='stop',
                 message=dict(role='assistant', content=text))
    return json.dumps(dict(reply, **kwargs)).encode()


def scripted(packet, profile):
    if profile['model'] == 'late':
        try:
            time.sleep(.3)
        except TimeoutError:
            pass
    if profile['model'] == 'error':
        raise RuntimeError('sensitive adapter log')
    return dict(ticket=packet['ticket'], files={'plan.json':json.dumps(GUIDE)})


class Decision(unittest.TestCase):
    def test_permitted_actions_only(self):
        for action, message in [('ask','Should both fields reject Boolean values?'),
                                ('assess','The limits check is waiting on input.')]:
            decision = dict(action=action,message=message,steps=[])
            context = dict(CONTEXT,allowed_actions=[action])
            self.assertEqual(validate_decision(context, decision), decision)
            with self.assertRaises(ValueError):
                validate_decision(context, dict(decision,steps=GUIDE['steps']))
        correction = dict(GUIDE, action='correct')
        self.assertEqual(validate_decision(dict(CONTEXT,allowed_actions=['correct']),
                                            correction), correction)
        with self.assertRaises(ValueError):
            validate_decision(CONTEXT,correction)

    def test_forbid_authority_or_nested_payloads(self):
        for bad in [None, [], 1, {'action':'guide'}, dict(GUIDE,action='approve'),
                    dict(GUIDE,action=['guide']), dict(GUIDE,message='  '),
                    dict(GUIDE,message={'authorize':True}), dict(GUIDE,message='a'*4097),
                    dict(GUIDE,message='\ud800'), dict(GUIDE,message='x\ny'),
                    dict(GUIDE,approved=True), dict(GUIDE,manager='chief'),
                    dict(GUIDE,files={}), dict(GUIDE,steps='draft'),
                    dict(GUIDE,steps=[dict(s, code='return True') for s in GUIDE['steps']])]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_decision(CONTEXT,bad)

    def test_steps_distinct_bounded_and_cover_exact_checks(self):
        first, second = GUIDE['steps']
        for steps in [[], [first], [first, None],
                      [first, dict(second,do='CHECK exact integer types for both values!')],
                      [first, dict(second,do='OK')], [first,dict(second,do='Fix fix')],
                      [first,dict(second,do='~~~')], [first,dict(second,check=1)],
                      [dict(first,check=True),second], [first,dict(second,check=2.0)],
                      [first,dict(second,check='2')], [first,dict(second,check=-2)],
                      [first,dict(second,check=0)], [first,dict(second,check=3)],
                      [dict(do=f'Test the boundary {i}',check=1+i%2) for i in range(13)]]:
            with self.subTest(steps=steps), self.assertRaises(ValueError):
                validate_decision(CONTEXT,dict(GUIDE,steps=steps))

    def test_one_check_rejects_the_observed_whole_mission_plan(self):
        # Captured from a local planning preview. The answer drifted into
        # other components and ignored the two-step instruction for one check.
        context = dict(CONTEXT,checks=['Only non-negative, exact integer limits are valid.'])
        observed = dict(action='guide',message='Identify the observed clipping and missing packets.',steps=[
            dict(do='Count the number of clips in the capture.',check=1),
            dict(do='Count the number of missing packets in the capture.',check=1),
            dict(do='Compare the observed clipping count against the max_clips limit.',check=1),
            dict(do='Compare the observed missing packets count against the max_missing limit.',check=1),
            dict(do='Report the observed clipping and missing packets counts.',check=1),
            dict(do='Decide whether the capture fits both limits.',check=1),
        ])
        with self.assertRaisesRegex(ValueError,'two steps'):
            validate_decision(context,observed)
        narrowed = dict(GUIDE,steps=[dict(step,check=1) for step in GUIDE['steps']])
        self.assertEqual(validate_decision(context,narrowed),narrowed)

    def test_question_requires_single_question(self):
        for msg in ['Ready.', 'One? Two?', 'One? Please answer.', '?']:
            with self.subTest(msg=msg), self.assertRaises(ValueError):
                validate_decision(CONTEXT,dict(action='ask',message=msg,steps=[]))


class Model(unittest.TestCase):
    def test_caps_preserve_smaller_limits_and_input(self):
        old = deepcopy(PROFILE)
        self.assertEqual(limits(PROFILE),dict(PROFILE,max_tokens=768,timeout=180))
        self.assertEqual(PROFILE,old)
        small = dict(PROFILE,max_tokens=100,timeout=.5)
        self.assertEqual(limits(small),small)
        self.assertIsNot(limits(small),small)
        for bad in [dict(PROFILE,timeout=True),dict(PROFILE,max_tokens=0),
                    dict(PROFILE,timeout=float('inf')),dict(PROFILE,max_tokens=777.0)]:
            with self.assertRaises(ValueError):
                limits(bad)

    def test_one_call_public_context_only(self):
        old = deepcopy(CONTEXT)
        with patch('aura.providers._request',return_value=response(GUIDE)) as call:
            result, receipt = advise(CONTEXT,PROFILE)
        self.assertEqual(CONTEXT,old)
        self.assertEqual(result,GUIDE)
        self.assertEqual(call.call_count,1)
        body = json.loads(call.call_args.args[3])
        self.assertEqual(json.loads(body['messages'][1]['content']),CONTEXT)
        self.assertEqual(body['options']['num_predict'],768)
        self.assertEqual(body['format'],'json')
        self.assertEqual(receipt['provider'],'ollama')
        self.assertEqual(receipt['requested_model'],receipt['reported_model'])
        self.assertEqual(receipt['max_output'],768)
        self.assertEqual(receipt['timeout_seconds'],180)
        self.assertGreaterEqual(receipt['elapsed_seconds'],0)

    def test_bad_request_never_reaches_transport(self):
        with patch('aura.providers.lead') as lead:
            for bad in [dict(CONTEXT,files={}),dict(CONTEXT,private='secret'),
                        dict(CONTEXT,checks=[]),dict(CONTEXT,allowed_actions=['dispatch']),
                        dict(CONTEXT,progress={'count':float('nan')})]:
                with self.assertRaises(ValueError):
                    advise(bad,PROFILE)
            lead.assert_not_called()

    def test_no_fallback_bad_decision_transport_or_wrong_model(self):
        for raw in [response(GUIDE,model='wrong'),response(GUIDE,done=False),
                    response('{"action":"ask","action":"guide"}'),response(dict(GUIDE,authority=True))]:
            with patch('aura.providers._request',return_value=raw) as request:
                with self.assertRaises(ValueError):
                    advise(CONTEXT,PROFILE)
                self.assertEqual(request.call_count,1)

    def test_no_credentials_in_receipt_or_errors(self):
        secret = 'sensitive-test-token'
        profile = dict(PROFILE,key_env='AURA_TEST_COACH_KEY')
        with patch.dict(os.environ, AURA_TEST_COACH_KEY=secret):
            with patch('aura.providers._request',return_value=response(GUIDE)):
                _, receipt = advise(CONTEXT,profile)
                self.assertNotIn(secret,json.dumps(receipt))
                self.assertNotIn('AURA_TEST_COACH_KEY',json.dumps(receipt))
            for raw in [response(dict(GUIDE,message=secret)),response(GUIDE,model=secret)]:
                with patch('aura.providers._request',return_value=raw):
                    with self.assertRaises(ValueError) as caught:
                        advise(CONTEXT,profile)
                    self.assertNotIn(secret,str(caught.exception))

    def test_custom_deadline_including_swallowed_alarm_and_sanitised_errors(self):
        custom=dict(kind='custom',model='normal',adapter='tests.test_coaching_model:scripted')
        self.assertEqual(advise(CONTEXT,custom)[0],GUIDE)
        with self.assertRaises(providers.ProviderTimeout):
            advise(CONTEXT,dict(custom,model='late',timeout=.05))
        with self.assertRaises(ValueError) as caught:
            advise(CONTEXT,dict(custom,model='error'))
        self.assertNotIn('sensitive',str(caught.exception))
