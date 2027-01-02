import sys; sys.path.insert(0, __import__('os').path.join(__import__('os').path.dirname(__file__), '..'))
from src import ouverture as o, rythme
# 1 vague + aveu + pas de promesse, IA muette
B=[{"titre":f"Titre du passage {k}","annonce":"Écoutez bien ce qu'il dit de cette affaire.","reaction":"La préfecture a signé ce papier. Et personne répond. C'est ça le scandale."} for k in range(1,6)]
def mk(h,i): return {"hook":h,"intro":i,"blocs":[dict(b) for b in B]}
H="Un étudiant en master reçoit l'ordre de quitter la France. Selon cette vidéo, la préfecture a signé sans motif. J'ai aucun moyen de le vérifier."
I="Il découvre ça un matin, dans sa boîte aux lettres. Et personne lui explique."
def boom(*a,**k): raise RuntimeError("503")
tx=mk(H,I); r=o.commentaire(tx,"fr","français",boom); print(1,r,'\n',tx["hook"],'|',tx["intro"],'\n',tx["blocs"][0]["reaction"]); assert not r and "aucun moyen" in tx["blocs"][0]["reaction"] and "Titre du passage 5" in tx["hook"]+tx["intro"]
# 2 rythme : promesse gardée après calage
tx=mk(H+" Et le pire arrive à la fin.",I+" "+" ".join(["Le dossier traîne depuis des mois sans réponse claire."]*6))
c=rythme.cibles(5,150,12); print(2,rythme.caler(c,tx,"français",boom,"",1,True)); assert "pire" in tx["hook"]; 
# 3 bonne ouverture : 0 appel
n=[0]
def ask(*a,**k): n[0]+=1; return {}
g={"hook":"633 malades ont attendu sur un brancard cette nuit-là à Lille. Et le pire, c'est ce que la direction a répondu aux familles. Personne a voulu signer."}
assert o.corriger(g,"fr","français",ask)[0] is g and n[0]==0
# 4 IA qui ajoute un chiffre / rate / réussit au 3e essai
rep=iter([{"hook":"En 2019, 800 malades sont morts. Et le pire arrive."*2},{"hook":"trop court"},{"hook":"Le système craque et la direction se tait, voilà ce que des familles racontent ce soir à Lille. Et le pire, c'est ce que la direction leur a répondu après. Personne veut signer."}])
t,ko=o.corriger({"hook":"Bonsoir à tous et bienvenue dans ce live. Le système craque et la direction se tait à Lille ce soir. Des familles racontent. Personne veut signer le papier aujourd'hui."},"fr","français",lambda *a,**k:next(rep)); print(4,t,ko); assert not ko
# 5 crédit épuisé : arrêt net conservé
class IAPayanteEpuisee(Exception): pass
def ep(*a,**k): raise IAPayanteEpuisee()
try: o.corriger({"hook":H+I},"fr","français",ep); assert 0
except IAPayanteEpuisee: pass
# 6 citation
for h in [H,"C'est un scandale. Un homme de 82 ans est mort. Et après ?","« On m'a dit de partir. Tout de suite. » Voilà ce que raconte ce père.",""]: print(6,o.choc_puis_citation(h,"« X. » C'est Kafka."))
assert o.choc_puis_citation(H,"")==[H]
# 7 arabe sans IA + marqueurs
t,ko=o.corriger({"hook":"خسر الناس أموالهم في ليلة واحدة [F3]. البنوك أغلقت أبوابها والحكومة ساكتة تماماً عن الموضوع كله. لا أحد يشرح للناس ماذا حدث فعلاً في تلك الليلة السوداء."},"ar","arabe",None,titres=["الفصل 3: من هرّب الأموال"]); print(7,t,ko); assert not ko and "[F3]" in t["hook"]
# 8 vague
print(8,o.defauts("Le système est devenu vraiment incroyable et tout le monde le sait bien. C'est une honte totale et ça continue encore et encore sans que rien change. La colère monte partout et le pire arrive.","fr"))
# 9 propriété sur tous les vrais scripts : sans IA, jamais de faible restant ; jamais un mot perdu hors installation
import glob,re
bad=0
for f in glob.glob('prompter/*/script_teleprompter.txt'):
    s=o.lu(open(f,encoding='utf-8').read()); l='ar' if len(re.findall('[\u0600-\u06ff]',s))>len(s)*.4 else 'fr'
    d=" ".join(s.split()[:230]); t,ko=o.corriger({"hook":d},l,"x",None,titres=["Ce que la préfecture a caché" if l=="fr" else "ما أخفته الحكومة"])
    if ko: bad+=1; print('  reste',f.split('/')[-2][:40],ko)
    assert o.promettre(t["hook"],l,["a b c"])==t["hook"] or ko
print("restants",bad)
t,ko=o.corriger({"hook":"Le système est devenu vraiment incroyable et tout le monde le sait bien. C'est une honte totale et ça continue encore et encore sans que rien change. La colère monte partout et le pire arrive.","intro":"Une femme de 82 ans a passé trois nuits dans un couloir. Personne est venu."},"fr","fr",boom); print(10,t,ko); assert not ko
print(11,o.choc_puis_citation(H,"« X. »"))
