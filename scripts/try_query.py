from app.rag.query import ask

tests = [
    ("digisoftic", "Kaunse contract mein auto-renewal hai, aur notice kitne din ka hai?"),
    ("digisoftic", "Kis contract mein customer ka data India ke bahar store ho sakta hai?"),
    ("digisoftic", "Office ka Wi-Fi password kya hai?"),
    ("acme",       "Kaunse contract mein auto-renewal hai?"),
]

for client, q in tests:
    r = ask(q, client_id=client)
    print(f"\n[{client}] {q}")
    print("Jawab:", r["answer"])
    print("Model:", r["model"])
    for s in r["sources"]:
        print(f"   {s['file']} (page {s['page']}), score {s['score']}")