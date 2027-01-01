.PHONY: install link update verify clean

install:
	@./script/install.sh

link:
	@./install install.yaml
	@overlay=linux; \
	if [ "$$(uname -s)" = "Darwin" ]; then overlay=macos; \
	elif grep -qi microsoft /proc/version 2>/dev/null; then overlay=wsl; \
	fi; \
	./install "install.$$overlay.yaml"

update:
	@git pull
	@make install

verify:
	@bash -n install
	@PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v

# Update LazyVim and all plugins; the config in apps/neovim is never touched
# and exact versions stay pinned in apps/neovim/lazy-lock.json.
nvim-update:
	@nvim --headless "+Lazy! update" +qa

clean:
	@echo "Cleaning..."
	@rm -rf ~/.tmux/plugins/tpm
	@rm -rf ~/.local/share/nvim/lazy ~/.local/share/nvim/plugged
	@echo "Done."
