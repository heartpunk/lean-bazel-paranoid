{
  description = "Pinned development and lint tools for lean-bazel-paranoid";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/master";

  outputs =
    { self, nixpkgs }:
    let
      eachSystem = nixpkgs.lib.genAttrs [
        "x86_64-linux"
        "aarch64-linux"
        "aarch64-darwin"
      ];
      tools =
        pkgs: with pkgs; [
          actionlint
          buildifier
          nixfmt
          python3
          ruff
          shellcheck
          shfmt
          ty
        ];
    in
    {
      checks = eachSystem (
        system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
        in
        {
          lint = pkgs.runCommand "lean-paranoid-lint" { nativeBuildInputs = tools pkgs; } ''
            export HOME=$TMPDIR
            cd ${self}
            bash ci/lint.sh
            touch "$out"
          '';
        }
      );
      devShells = eachSystem (
        system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
        in
        {
          default = pkgs.mkShellNoCC {
            packages = tools pkgs ++ [ pkgs.git ];
          };
        }
      );
    };
}
