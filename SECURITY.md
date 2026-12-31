# Security

Use GitHub's private vulnerability reporting option under the Security tab if available. If unavailable, open a public issue asking for a private contact channel without disclosing details. Never attach credentials, raw logs or private source code.

For a private report include the affected commit, environment, observed behavior and impact. Replace sensitive paths and inputs with synthetic examples.

Configuration files and build scripts are executable inputs. Neither tool provides a sandbox. Keep analysis jobs away from secrets and privileged runners. Review all reports before sharing them.
