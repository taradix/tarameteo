import { Component, type ReactNode } from "react";
import { Translation } from "react-i18next";

export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <Translation>
        {(t) => (
          <p role="alert" className="m-4 rounded border border-red-300 bg-red-50 p-3 text-sm text-red-700">
            {t("app.error")}
          </p>
        )}
      </Translation>
    );
  }
}
