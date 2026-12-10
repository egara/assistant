{
  description = "Assistant - A lightweight, agentic AI Desktop Assistant";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
  };

  outputs =
    { self, nixpkgs }:
    let
      allSystems = [
        "x86_64-linux"
        "aarch64-linux"
      ];
      forAllSystems = f: nixpkgs.lib.genAttrs allSystems (system: f nixpkgs.legacyPackages.${system});
      voicesDict = import ./voices.nix;
    in
    {
      packages = forAllSystems (
        pkgs:
        let
          pythonEnv = pkgs.python3.withPackages (
            ps: with ps; [
              openai
              ddgs
              requests
              beautifulsoup4
              langdetect
              edge-tts
              pyqt6
              pypdf
              mcp
            ]
          );

          # Whisper is mandatory, so it stays hardcoded here
          whisperSmall = pkgs.fetchurl {
            url = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small-q8_0.bin";
            sha256 = "49c8fb02b65e6049d5fa6c04f81f53b867b5ec9540406812c643f177317f779f";
          };

          # Wrap the derivation in a function so it can be overridden by the user!
          assistant-derivation =
            {
              voices ? [ "en_US-lessac-medium" ],
            }:
            pkgs.stdenv.mkDerivation rec {
              pname = "assistant";
              version = "1.5.0";

              src = ./.;

              buildInputs = [
                pythonEnv
                pkgs.qt6.qtbase
                pkgs.qt6.qtwayland
              ];
              nativeBuildInputs = [
                pkgs.makeWrapper
                pkgs.sox
                pkgs.qt6.wrapQtAppsHook
              ];

              # Dynamically generate the copy commands ONLY for the requested voices
              fetchedVoices = pkgs.lib.concatMapStringsSep "\n" (
                voiceName:
                let
                  v = voicesDict.${voiceName};
                  onnxFile = pkgs.fetchurl {
                    url = v.onnxUrl;
                    sha256 = v.onnxHash;
                  };
                  jsonFile = pkgs.fetchurl {
                    url = v.jsonUrl;
                    sha256 = v.jsonHash;
                  };
                in
                ''
                  cp ${onnxFile} $out/share/assistant/models/${voiceName}.onnx
                  cp ${jsonFile} $out/share/assistant/models/${voiceName}.onnx.json
                ''
              ) voices;

              installPhase = ''
                mkdir -p $out/bin $out/libexec $out/lib/assistant $out/share/assistant/sounds $out/share/assistant/models $out/share/applications $out/share/icons/hicolor/scalable/apps

                if [ -d "sounds" ] && [ "$(ls -A sounds 2>/dev/null)" ]; then
                  cp sounds/* $out/share/assistant/sounds/
                else
                  sox -n $out/share/assistant/sounds/start.wav synth 0.1 sine 800 vol 0.5
                  sox -n $out/share/assistant/sounds/stop.wav synth 0.15 sine 400 vol 0.5
                fi

                cp src/ui.qml $out/share/assistant/ui.qml
                cp src/ui.qml $out/lib/assistant/ui.qml
                if [ -f "src/hyprland_knowledge.json" ]; then
                  cp src/hyprland_knowledge.json $out/share/assistant/hyprland_knowledge.json
                fi
                if [ -d "src/knowledge" ]; then
                  mkdir -p $out/share/assistant/knowledge
                  cp -r src/knowledge/* $out/share/assistant/knowledge/
                fi
                if [ -d "src/roles" ]; then
                  mkdir -p $out/share/assistant/roles
                  cp -r src/roles/* $out/share/assistant/roles/
                fi

                cp ${whisperSmall} $out/share/assistant/models/ggml-small.bin

                ${fetchedVoices}

                cp trigger.sh $out/libexec/assistant-unwrapped
                chmod +x $out/libexec/assistant-unwrapped

                mkdir -p $out/lib/assistant
                cp -r src/properties $out/lib/assistant/
                cp -r src/tools $out/lib/assistant/
                cp -r src/routing $out/lib/assistant/
                cp -r src/commands $out/lib/assistant/
                cp -r src/mcp_client $out/lib/assistant/
                cp -r src/llm $out/lib/assistant/
                cp -r src/voice $out/lib/assistant/
                cp src/assistant-gui.py $out/lib/assistant/assistant-gui.py

                cat << 'EOF' > $out/bin/assistant-gui
                #!/usr/bin/env bash
                export PYTHONPATH="@out@/lib/assistant:$PYTHONPATH"
                exec python3 @out@/lib/assistant/assistant-gui.py "$@"
                EOF
                substituteInPlace $out/bin/assistant-gui \
                  --replace "@out@" "$out"
                chmod +x $out/bin/assistant-gui

                cat << 'EOF' > $out/bin/assistant
                #!/usr/bin/env bash
                mkdir -p "$HOME/.local/share/assistant/sounds" "$HOME/.local/share/assistant/models"

                ln -sf @out@/share/assistant/sounds/* "$HOME/.local/share/assistant/sounds/"
                ln -sf @out@/share/assistant/models/* "$HOME/.local/share/assistant/models/"

                # Initialize user mutable hyprland knowledge base if it does not exist
                if [ ! -f "$HOME/.local/share/assistant/hyprland_knowledge.json" ] && [ -f "@out@/share/assistant/hyprland_knowledge.json" ]; then
                  cp "@out@/share/assistant/hyprland_knowledge.json" "$HOME/.local/share/assistant/hyprland_knowledge.json"
                  chmod 644 "$HOME/.local/share/assistant/hyprland_knowledge.json"
                fi

                # Initialize user mutable SicOS modular knowledge base in ~/.config/assistant/knowledge
                if [ -d "@out@/share/assistant/knowledge" ]; then
                  mkdir -p "$HOME/.config/assistant/knowledge"
                  for f in "@out@"/share/assistant/knowledge/*; do
                    bname=$(basename "$f")
                    if [ ! -f "$HOME/.config/assistant/knowledge/$bname" ]; then
                      cp "$f" "$HOME/.config/assistant/knowledge/$bname"
                      chmod 644 "$HOME/.config/assistant/knowledge/$bname"
                    fi
                  done
                fi

                export PATH="@path@:$PATH"
                exec @out@/libexec/assistant-unwrapped "$@"
                EOF

                substituteInPlace $out/bin/assistant \
                  --replace "@out@" "$out" \
                  --replace "@path@" "${
                    pkgs.lib.makeBinPath [
                      pkgs.sox
                      pkgs.jq
                      pkgs.piper-tts
                      pkgs.whisper-cpp
                      pkgs.wl-clipboard
                      pkgs.grim
                      pkgs.playerctl
                      pkgs.wireplumber
                      pkgs.xclip
                      pkgs.maim
                      pkgs.xdotool
                      pkgs.wmctrl
                      pkgs.ffmpeg-headless
                      pythonEnv
                    ]
                  }:$out/bin"
                  
                chmod +x $out/bin/assistant

                if [ -f "assets/assistant.svg" ]; then
                  cp assets/assistant.svg $out/share/icons/hicolor/scalable/apps/assistant.svg
                fi
                if [ -f "assets/assistant.desktop" ]; then
                  cp assets/assistant.desktop $out/share/applications/assistant.desktop
                  substituteInPlace $out/share/applications/assistant.desktop \
                    --replace "@exec@" "$out/bin/assistant"
                fi
                  
                wrapProgram $out/bin/assistant-gui \
                  --set-default QT_QUICK_BACKEND software \
                  --prefix PATH : ${
                    pkgs.lib.makeBinPath [
                      pkgs.sox
                      pkgs.piper-tts
                      pkgs.whisper-cpp
                      pkgs.wireplumber
                      pkgs.wmctrl
                      pkgs.grim
                      pkgs.maim
                      pkgs.xdotool
                      pkgs.ffmpeg-headless
                      pkgs.libnotify
                      pkgs.jq
                      pythonEnv
                    ]
                  }
              '';
            };
        in
        {
          default = pkgs.callPackage assistant-derivation { };
        }
      );

      apps = forAllSystems (pkgs: {
        default = {
          type = "app";
          program = "${self.packages.${pkgs.system}.default}/bin/assistant";
        };
      });

      homeManagerModules.default =
        {
          config,
          lib,
          pkgs,
          ...
        }:
        let
          cfg = config.programs.assistant;

          shortToFull = {
            "en" = "en_US-lessac-medium";
            "ar" = "ar_JO-kareem-medium";
            "fr" = "fr_FR-upmc-medium";
            "es" = "es_ES-sharvard-medium";
            "de" = "de_DE-thorsten-medium";
            "it" = "it_IT-riccardo-xlow";
            "ja" = "ja_JP-dani-low";
            "pt" = "pt_PT-tugao-medium";
            "ru" = "ru_RU-denis-medium";
            "zh" = "zh_CN-huashan-medium";
          };
        in
        {
          options.programs.assistant = {
            enable = lib.mkEnableOption "Assistant AI Desktop Assistant";
            package = lib.mkOption {
              type = lib.types.package;
              default = self.packages.${pkgs.stdenv.hostPlatform.system}.default;
              description = "The Assistant package to install.";
            };
            settings = lib.mkOption {
              type = lib.types.attrs;
              default = { };
            };
            defaultRole = lib.mkOption {
              type = lib.types.lines;
              default = "";
              description = "Default role system prompt instructions placed in ~/.config/assistant/roles/default.md.";
            };
            enableConfig = lib.mkOption {
              type = lib.types.bool;
              default = true;
              description = "Whether to generate and manage ~/.config/assistant/config.json via Home Manager. Set to false to use an existing local config file.";
            };
            enableDefaultRole = lib.mkOption {
              type = lib.types.bool;
              default = true;
              description = "Whether to generate and manage ~/.config/assistant/roles/default.md via Home Manager. Set to false to use an existing local role file.";
            };
          };

          config = lib.mkIf cfg.enable (
            let
              requestedVoices =
                if cfg.settings ? voice && cfg.settings.voice ? tts_offline_voices then
                  cfg.settings.voice.tts_offline_voices
                else
                  [ "en" ];

              mappedVoices = map (v: shortToFull.${v} or shortToFull."en") requestedVoices;

              generatedLocalModels = builtins.listToAttrs (
                map (v: {
                  name = v;
                  value = "~/.local/share/assistant/models/${shortToFull.${v} or shortToFull."en"}.onnx";
                }) requestedVoices
              );

              finalSettings = cfg.settings // {
                voice = (cfg.settings.voice or { }) // {
                  tts_local_models = generatedLocalModels;
                };
              };
            in
            {
              home.packages = [
                (cfg.package.override { voices = mappedVoices; })
              ];

              xdg.configFile."assistant/config.json" = lib.mkIf (cfg.enableConfig && finalSettings != { }) {
                text = builtins.toJSON finalSettings;
              };
              xdg.configFile."assistant/roles/default.md" = lib.mkIf (cfg.enableDefaultRole && cfg.defaultRole != "") {
                text = cfg.defaultRole;
              };
            }
          );
        };
    };
}
