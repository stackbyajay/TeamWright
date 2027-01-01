"""Read-only comparison of private local journal and checked Digest #001."""
import json
from pathlib import Path
from aura import workforce, knowledge
from aura.engineering import digest, require
from tools.research_register import read, SCOPE, lesson, render, MARKDOWN


def check(root):
    doc=read()
    require(render(doc)==MARKDOWN.read_text(encoding='utf-8'),'register mismatch')
    for entry in doc['execution']:
        evidence=(root/entry['source']).resolve()
        require(evidence.is_relative_to(root.resolve()) and evidence.is_file(),'missing follow-up evidence')
    with workforce.connection(root/'journal/teamwright.sqlite') as db:
        require(db.execute('PRAGMA integrity_check').fetchone()==('ok',),'journal integrity')
        snap=knowledge.snapshot(db,SCOPE)
        require(snap['public']==[] and snap['revision']==snap['generation']==digest([]),'unexpected public change')
        private={r['key']:r for r in snap['private']}
        require(set(private)=={r['id'] for r in doc['entries']},'journal scope drift')
        for row in doc['entries']:
            entry=private[row['id']]
            require((entry['text'],entry['source'])==lesson(doc,row) and entry['scope']==SCOPE
                    and entry['author']!=entry['reviewer'] and entry['status']=='approved'
                    and entry['visibility']=='private','manager record drift')
        head=db.execute('SELECT seq,seal FROM knowledge_head WHERE singleton=1').fetchone()
        return dict(visibility='local manager',scope=SCOPE,private_records=len(private),
                    public_records=0,events=head[0],journal_seal=head[1],digest=digest(doc),
                    ai_reviewers={k:private[k]['reviewer'] for k in sorted(private)})
if __name__=='__main__':
    print(json.dumps(check(Path(__file__).resolve().parents[2]),indent=2,sort_keys=True))
