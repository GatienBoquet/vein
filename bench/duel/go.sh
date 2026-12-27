mount --bind /home/claude/work/duel/bundle.crt "$(readlink -f /etc/ssl/certs/ca-certificates.crt)"
cd /home/claude/work/duel; export CA=$PWD/ca.crt CERT=$PWD/chain.crt KEY=$PWD/s.key
exec python3 ../bench/lo.py python3 -I jeu2.py --https x "$@"
