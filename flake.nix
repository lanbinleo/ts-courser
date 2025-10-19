{
  description = "TS-Courser development environment";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    flake-parts.url = "github:hercules-ci/flake-parts";
  };

  outputs =
    inputs@{
      flake-parts,
      ...
    }:
    flake-parts.lib.mkFlake { inherit inputs; } {
      systems = [
        "x86_64-linux"
        "aarch64-linux"
      ];
      perSystem =
        {
          pkgs,
          ...
        }:
        let
          ld-libraries = with pkgs; [
            file
          ];
        in
        {
          devShells.default = pkgs.mkShell {
            packages = with pkgs; [
              uv
              python3
            ];

            shellHook = ''
              export LD_LIBRARY_PATH=${pkgs.lib.makeLibraryPath ld-libraries}''${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}
            '';
          };
        };
    };
}
