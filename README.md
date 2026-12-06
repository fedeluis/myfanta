# myfanta
This application tries to implement and automate the stuff that I have to do in preparation of the auction or in the auction itself.

## Avvio

Installa le dipendenze con `python -m pip install -r requirements.txt`, quindi avvia
l'applicazione con `python main.py` (o equivalentemente `python -m myfanta`).

## Struttura del codice

Il codice è organizzato nel pacchetto `myfanta`:

- `myfanta/constants.py` — colonne, percorsi e valori costanti condivisi.
- `myfanta/settings.py` — lettura, validazione e scrittura dei file JSON di
  configurazione.
- `myfanta/fileio.py` — scrittura atomica dei file (nessun file corrotto in caso
  di errore a metà scrittura).
- `myfanta/formatting.py` — formattazione dei crediti.
- `myfanta/data/` — accesso ai dati: `storage.py` (CSV e lista giocatori),
  `studio.py` (importazione Excel, lettura e ordinamento dei CSV di studio).
- `myfanta/ui/` — interfaccia Qt: `main_window.py` (finestra principale),
  `auction.py` (finestra d'asta), `models.py` e `delegates.py` (tabella Studio),
  `config_editor.py` (editor della configurazione).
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
mentre il budget viene riletto a ogni importazione e a ogni apertura dell'asta.

## Modalità Studio

In modalità **Studio**, seleziona il file Excel delle quotazioni. L'app crea accanto
al file quattro CSV (`MyFanta_<ruolo>_<data_ora>.csv`) e permette di aprirne uno
per modificare Fascia, Appunti e Massimo. Puoi cercare per nome, selezionare più
righe con Ctrl/Shift e applicare a tutte la stessa Fascia o lo stesso Massimo.
Massimo parte da 1 ed è espresso in percentuale (1-100). Al salvataggio le righe
vengono ordinate per Fascia decrescente e, a parità di fascia, per FVM decrescente.
Nei CSV iniziali il FVM viene proporzionato dal budget di riferimento di 1000 a
quello impostato in `conf/regole_lega.json`, arrotondando il risultato per eccesso.
Dopo il primo salvataggio il pulsante diventa **Salva e chiudi** e consente di
passare a un altro CSV.

## Modalità Asta

In modalità **Asta**, le colonne e i posti disponibili sono letti da
`conf/composizione_squadra.json`; gli acquisti sono registrati in
`data/lista_giocatori.csv`. Premi **Apri CSV** sotto al ruolo desiderato e seleziona
il CSV di studio corrispondente. La colonna Massimo mostra il limite in crediti
calcolato come percentuale del budget in `conf/regole_lega.json`. **Acquista**
chiede la spesa, **Elimina** rimuove il giocatore dal CSV di studio; **Salva**
applica le modifiche e aggiorna la rosa. La finestra non consente di superare il
numero di posti configurato per il ruolo e mostra la spesa del ruolo e il budget
residuo complessivo, aggiornandoli a ogni salvataggio. Gli acquisti sono evidenziati
in verde oliva. Nella finestra principale sono visibili i crediti spesi totali e,
per ciascun ruolo, la spesa e la percentuale del budget utilizzato. **Salva e chiudi**
torna alla finestra principale.

## Test

I test si eseguono con `python -m unittest discover -s tests`.
