# myfanta
This application tries to implement and automate the stuff that I have to do in preparation of the auction or in the auction itself.

## Avvio

Installa le dipendenze con `python -m pip install -r requirements.txt`, quindi avvia
l'applicazione con `python main.py` (o equivalentemente `python -m myfanta`).

Le immagini seguenti mostrano l'applicazione con dati di esempio; l'aspetto può
variare in base al sistema e al tema.

![Schermata iniziale con le modalità Studio, Asta e Configurazione](docs/screenshots/home.png)

## Struttura del codice

Il codice è organizzato nel pacchetto `myfanta`:

- `myfanta/constants.py` — colonne, percorsi e valori costanti condivisi.
- `myfanta/settings.py` — lettura, validazione e scrittura dei file JSON di
  configurazione.
- `myfanta/paths.py` — percorsi di configurazione e dati, sostituibili nei test.
- `myfanta/fileio.py` — scrittura atomica dei file (nessun file corrotto in caso
  di errore a metà scrittura).
- `myfanta/formatting.py` — formattazione dei crediti.
- `myfanta/data/` — accesso ai dati: `storage.py` (CSV e lista giocatori),
  `studio.py` (importazione Excel e regole Studio), `auction.py` (stato e
  salvataggio dell'asta, indipendenti da Qt).
- `myfanta/ui/` — interfaccia Qt: `main_window.py` (navigazione), `studio_page.py`
  e `auction_page.py` (pagine), `auction.py` (finestra d'asta), `models.py` e
  `delegates.py` (tabella Studio), `config_editor.py` (editor della configurazione).
- `main.py` — punto di ingresso.

## Configurazione

I file di configurazione JSON sono in `conf/`:

- `composizione_squadra.json` — ruoli e numero di posti in rosa.
- `regole_lega.json` — budget della lega.
- `fasce.json` — valori numerici delle fasce e relative etichette.

Dalla schermata iniziale il pulsante **Configurazione** elenca i file disponibili:
premendo sul nome di un file si apre una finestra che mostra le coppie
chiave-valore esistenti (modificabili) e permette di aggiungerne di nuove con
**Aggiungi coppia**. I valori numerici vengono salvati come numeri, gli altri come
testo. Le chiavi vuote o duplicate vengono segnalate al salvataggio. Le modifiche
alla composizione della squadra e alle fasce hanno effetto al prossimo avvio,
mentre il budget viene riletto a ogni importazione, salvataggio in Studio e
apertura dell'asta. Dalla stessa finestra è disponibile **Ripristina asta**, che
previa conferma elimina `data/giocatori_acquistati.csv` e
`data/giocatori_chiamati.csv` per iniziare una nuova asta.

## Modalità Studio

In modalità **Studio**, seleziona un CSV di studio già creato per riprendere il
lavoro, oppure il file Excel delle quotazioni. Nel secondo caso l'app crea accanto
al file quattro CSV (`MyFanta_<ruolo>_<data_ora>.csv`) e permette di aprirne uno.
Puoi modificare Fascia e Appunti e scegliere tra **Perc. massima** e **Val. massimo**.
I nuovi CSV conservano anche l'Id del giocatore, senza mostrarlo nella tabella.
La percentuale va da 0 a 100, con una cifra decimale inseribile con virgola o punto;
i crediti sono interi da 0 al budget. Puoi cercare per nome, selezionare più righe
con Ctrl/Shift e applicare a tutte lo stesso valore.

![Modalità Studio con la tabella dei giocatori e i comandi di modifica](docs/screenshots/studio.png)

Il CSV salva entrambe le rappresentazioni: al salvataggio quella non selezionata
viene ricalcolata per tutte le righe usando il budget corrente. I crediti sono
arrotondati all'intero più vicino (i mezzi per eccesso), senza superare il budget;
la percentuale calcolata dai crediti è arrotondata a una cifra decimale. Cambiare
modalità può quindi causare differenze dovute agli arrotondamenti. I CSV creati
prima dell'aggiunta della colonna crediti non sono compatibili e vanno rigenerati.
Anche i CSV precedenti privi della colonna Id non sono compatibili e vanno rigenerati.
Le righe vengono ordinate per Fascia decrescente e, a parità di fascia, per FVM decrescente.
Nei CSV iniziali il FVM viene proporzionato dal budget di riferimento di 1000 a
quello impostato in `conf/regole_lega.json`, arrotondando il risultato per eccesso.
Dopo il primo salvataggio, **Salva e chiudi** torna alla schermata iniziale,
mentre **Salva e apri altro** permette di selezionare un altro CSV.

## Modalità Asta

In modalità **Asta**, le colonne e i posti disponibili sono letti da
`conf/composizione_squadra.json`; all'apertura vengono preparati i file
`data/giocatori_acquistati.csv` e `data/giocatori_chiamati.csv`. Premi **Apri CSV**
sotto al ruolo desiderato e seleziona il CSV di studio corrispondente. La colonna
**Val. massimo** mostra i crediti salvati nel CSV, senza ricalcolarli se il budget
è cambiato. **Acquista** chiede la spesa, **Elimina** segna il giocatore come
chiamato/eliminato (riga rossa con testo bianco, pulsante **Ripristina** e pulsante
**Eliminato** disabilitato) senza modificare il CSV di studio; **Ripristina**
annulla l'eliminazione. Sui giocatori acquistati il pulsante di eliminazione è
vuoto e disabilitato. **Salva** applica le modifiche su `giocatori_acquistati.csv`
e `giocatori_chiamati.csv` e aggiorna la rosa. La finestra non consente di superare
il numero di posti configurato per il ruolo e mostra la spesa del ruolo e il budget
residuo complessivo, aggiornandoli a ogni salvataggio. Gli acquisti sono evidenziati
in verde oliva. Nella finestra principale sono visibili i crediti spesi totali e,
per ciascun ruolo, la spesa e la percentuale del budget utilizzato. **Salva e chiudi**
torna alla pagina dell'asta.

![Schermata dell'asta con rosa, ruoli e crediti spesi](docs/screenshots/asta.png)

![Tabella dell'asta con giocatori acquistati, chiamati e disponibili](docs/screenshots/asta-giocatori.png)

Con **Gestione asta** puoi rimuovere chiamate e acquisti registrati, senza aprire
un CSV di studio. La tabella mostra prima i chiamati e poi gli acquistati, in
ordine inverso di registrazione. **Elimina** prepara la rimozione; **Conferma**
la salva e aggiorna rosa e crediti, mentre **Chiudi senza salvare** la annulla.
Per i dati registrati prima di questa funzione, l'ordine disponibile è quello
delle righe nei file e può non rispecchiare l'ordine effettivo delle operazioni.

![Gestione asta con giocatori chiamati e acquistati e pulsanti di eliminazione](docs/screenshots/gestione-asta.png)

Il pulsante ↗ alla colonna **Link** apre la scheda del giocatore su Fantacalcio.it;
è disabilitato quando mancano i dati necessari per costruire il collegamento.

Le scritture dei singoli file sono atomiche. Il salvataggio dell'asta aggiorna
però due file distinti (`giocatori_acquistati.csv` e `giocatori_chiamati.csv`):
se il secondo salvataggio fallisce, l'app tenta di ripristinare il primo file e
segnala eventuali errori di ripristino. Una chiusura improvvisa tra le due scritture
non è una transazione atomica: in quel caso controlla entrambi i file prima di
proseguire. Anche l'importazione Excel può creare solo una parte dei CSV se si
verifica un errore; i file già creati vengono indicati nel messaggio.

## Sviluppo e test

Installa gli strumenti con `python -m pip install -r requirements-dev.txt`.
I controlli eseguiti anche in CI sono:

```sh
python -m ruff check .
python -m ruff format --check .
python -m mypy
QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests
```

Il controllo dei tipi è introdotto gradualmente e per ora copre soltanto
`fileio.py`, `formatting.py` e `paths.py`. Per formattare il codice usa
`python -m ruff format .`.

### CI su GitHub

Il workflow `.github/workflows/ci.yml` esegue questi controlli su Linux con
Python 3.14 per ogni pull request verso `main`, incluse quelle da `devel`.
Un controllo fallito viene segnalato nella pull request, che rimane aperta.

Per impedire il merge quando la CI fallisce o non è ancora terminata, nelle
impostazioni del repository configura una regola di protezione o un ruleset per
`main` e rendi obbligatorio il controllo **CI - test e qualità**. Il controllo
deve essere stato eseguito almeno una volta prima di poterlo selezionare. Per
applicare la regola anche agli amministratori, disabilita il bypass. Un controllo
riuscito non effettua automaticamente il merge: restano valide le altre eventuali
regole del repository.
