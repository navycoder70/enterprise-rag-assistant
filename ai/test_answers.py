"""Check the extractive answer actually shown in the playground, not a generated LLM response."""
import json
from pathlib import Path
root=Path(__file__).parent
facts=['3 iş günü','48 saat','her pazartesi','15 dakika','08.00','30 gün','cuma günü','bölge yöneticisi','yedi saat','karantina rafına','satış öncesi','yüzde on','kalite ekibine','güvenlik masasına','müdüre eposta','iki hafta önce','çift imza','beş parça','bir yıl','22.00']
def evaluate():
    data=json.loads((root/'playground.json').read_text(encoding='utf-8'))
    docs=data['docs']
    assert len(docs)==len(facts)
    for i,f in enumerate(facts):
        assert [j for j,d in enumerate(docs) if f in d]==[i]
    report={}
    for method in data['traces'][0]['results']:
        mistakes=[]
        abstain=0
        for row in data['traces']:
            top=row['results'][method]['top']
            answer=docs[top[0][0]] if top else ''
            fact=facts[row['label']]
            if not answer: abstain+=1
            if fact not in answer:
                mistakes.append(dict(query=row['q'],required=fact,answer=answer))
        n=len(data['traces'])
        report[method]=dict(total=n,correct=n-len(mistakes),wrong=len(mistakes)-abstain,abstain=abstain,errors=mistakes)
    return report

def test_answer_evaluation():
    for r in evaluate().values():
        assert r['correct']+r['wrong']+r['abstain']==r['total']==100

if __name__=='__main__':
    results=evaluate()
    (root/'answers.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    for name,r in results.items():print(name,r['correct'],r['wrong'],r['abstain'])
