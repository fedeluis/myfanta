# myfanta
This application tries to implement and automate the stuff that I have to do in preparation of the auction or in the auction itself.

## Avvio

Installa le dipendenze con `python -m pip install -r requirements.txt`, quindi avvia
l'applicazione con `python main.py`.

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
