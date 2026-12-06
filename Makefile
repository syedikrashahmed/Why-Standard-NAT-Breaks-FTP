# Demo shortcuts. Run from the project folder.  Do NOT use sudo with make (it asks when needed).
S = ./scripts
C = sudo ip netns exec ns-client python3 client/myftp.py --host 10.20.0.10 --quiet

.PHONY: auth up prep evidence fail passive watch fix conntrack proof results down

auth:
	@sudo -v

up: auth
	@sudo $(S)/setup.sh && sudo $(S)/services.sh start && sudo $(S)/scenario.sh baseline

prep: up
	@sudo $(S)/evidence.sh | tee results/evidence_routing.txt
	@-sudo $(S)/demo_capture.sh A-off
	@sudo $(S)/demo_capture.sh A-on
	@echo "Prep done. Now run: make proof"

evidence:
	@cat results/evidence_routing.txt

fail: auth
	@-sudo $(S)/demo_capture.sh A-off

passive: auth
	@sudo $(S)/scenario.sh A-off
	@$(C) --mode passive get file_1MB.bin --out /tmp/p.bin && echo "PASSIVE WORKS"

watch:
	@sudo ip netns exec ns-r1 conntrack -E

fix: auth
	@sudo $(S)/demo_capture.sh A-on

conntrack:
	@sudo ip netns exec ns-r1 conntrack -L

proof:
	@wireshark -r pcaps/demo_A-on_before_R1_lan.pcap -Y 'ftp.request.command == "PORT"' &
	@wireshark -r pcaps/demo_A-on_after_R1_wan.pcap -Y 'ftp.request.command == "PORT"' &

results:
	@cat results/matrix.md
	@xdg-open results/throughput_100MB.png >/dev/null 2>&1 &

down:
	@sudo $(S)/teardown.sh
