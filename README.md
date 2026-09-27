# myfanta
This application tries to implement and automate the stuff that I have to do in preparation of the auction or in the auction itself.

## Avvio

Installa le dipendenze con `python -m pip install -r requirements.txt`, quindi avvia
l'applicazione con `python main.py`.

In modalità **Studio**, seleziona il file Excel delle quotazioni. L'app crea accanto
al file quattro CSV (`MyFanta_<ruolo>_<data_ora>.csv`) e permette di aprirne uno
per modificare Fascia, Appunti, Massimo e Budget. Massimo parte da 1 ed è espresso
in percentuale (0-100); Budget parte da 500 e resta uguale su tutte le righe anche
quando viene modificato. Premi **Salva** per salvare; dopo il salvataggio il pulsante
diventa **Salva e chiudi** e consente di passare a un altro CSV.
