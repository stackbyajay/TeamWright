import unittest
from html.parser import HTMLParser
from evidence_page import render


class Parse(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids=set()
        self.tags=[]
        self.sources=[]

    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        self.tags.append(tag)
        if 'id' in attrs:
            self.ids.add(attrs['id'])
        if tag in ('script','link','iframe','img') and ('src' in attrs or 'href' in attrs):
            self.sources.append(tag)


def row():
    return dict(id='case',ms=0,suite='Thermal',name='Energy',status='PASS',detail='')


class UI(unittest.TestCase):
    def test_document(self):
        p=Parse()
        p.feed(render([]))
        self.assertTrue({'search','status','sort','reset','count'}<=p.ids)
        self.assertTrue({'html','head','meta','style','script','tbody'}<=set(p.tags))
        self.assertFalse(p.sources)

    def test_bad_record(self):
        for k,v in dict(id='',ms=True,suite=' ',name=None,status='OK',detail=False,extra=0).items():
            with self.assertRaises(ValueError):
                render([dict(row(),**{k:v})])
        for invalid in [None,{},[row(),row()],[row()]*5001,[dict(row(),ms=-1)],[dict(row(),ms=2.0)]]:
            with self.assertRaises(ValueError):
                render(invalid)

    def test_data_is_text(self):
        label='</script><fake-display>hello</fake-display>'
        p=Parse()
        p.feed(render([dict(row(),detail=label)]))
        self.assertNotIn('fake-display',p.tags)
        self.assertIn('script',p.tags)

    def test_all_statuses_and_preservation(self):
        rows=[dict(row(),id=str(i),status=status,ms=None) for i,status in
              enumerate(('FAIL','PASS','NOT_TESTED','ERROR'))]
        copies=[r.copy() for r in rows]
        page=render(rows)
        self.assertEqual(rows,copies)
        self.assertTrue(all(r['status'] in page for r in rows))
