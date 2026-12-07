# Platform: GitLab

Same abstract operations, mapped to the `glab` CLI.

| Operation | Command |
| --- | --- |
| List findings | `glab issue list --label serpette:hypothesis --all` |
| Open issue | `glab issue create --title ... --description ... --label serpette:hypothesis` |
| Split a finding | A new issue whose description starts with the line `Part of #N`, with a stage label of its own |
| Comment | `glab issue note N --message ...` |
| Change label | `glab issue update N --label serpette:confirmed --unlabel serpette:hypothesis` |
| Open MR | `glab mr create --title ... --description ... --label serpette`, with a line `Owners:` listing what `python scripts/scope.py owners <changed files>` prints, in backticks |
| Review | `glab mr approve N` / `glab mr note N --message ...` |

Questions for a person work as in `github.md`: one issue labelled `serpette:questions`, body copied out with `glab issue view N --output json` (field `description`; add `--comments` for the notes) and back with `glab issue update N --description "$(cat .serpette/questions.md)"`.

Labels and permissions are the same as in `github.md`.

Not yet on GitLab: `scripts/backlog.py` refuses, the change budget does not leave out serpette's own merged branches, and `scripts/scan.py --account` checks the dispositions file only. When `backlog.py` refuses here, list the `serpette:` issues with the command above, skip `backlog.py take`, work this run's new hypotheses only, and start the summary by saying that earlier findings were sorted by hand.
