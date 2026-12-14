import { useState } from "react";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { WebFormOut } from "@/lib/types";
import { FormEditor } from "./FormEditor";

// BUG-45: после «Перевыпустить ключ» окно показывало старый, уже отозванный
// ключ, а «Скопировать» копировало только <script> без <div>.

const rotated = vi.fn();
vi.mock("@/lib/hooks/use-forms", () => ({
  useCreateForm: () => ({ mutate: vi.fn(), isPending: false }),
  useUpdateForm: () => ({ mutate: vi.fn(), isPending: false }),
  useRotateFormKey: () => ({
    isPending: false,
    mutate: (id: string, opts?: { onSuccess?: (f: WebFormOut) => void }) => {
      rotated(id);
      opts?.onSuccess?.({ ...form, ingest_token: "new-key" });
    },
  }),
}));
vi.mock("@/lib/hooks/use-pipelines", () => ({
  usePipelines: () => ({ data: [], isLoading: false }),
}));
vi.mock("@/lib/hooks/use-users", () => ({
  useUsers: () => ({ data: { items: [] }, isLoading: false }),
}));

const form = {
  id: "f1",
  name: "Заявка с сайта",
  slug: "site",
  fields_json: [],
  target_pipeline_id: null,
  target_stage_id: null,
  redirect_url: null,
  embed_snippet: '<script src="https://x/embed.js"></script>',
  default_assignee_id: null,
  contact_task_sla_hours: 2,
  source_label: null,
  notify_email: null,
  ingest_token: "old-key",
  autoreply_enabled: false,
  autoreply_subject: null,
  autoreply_body: null,
} as unknown as WebFormOut;

function Harness() {
  const [editing, setEditing] = useState<WebFormOut>(form);
  return <FormEditor open form={editing} onClose={() => {}} onSaved={setEditing} />;
}

describe("FormEditor: ключ и код для вставки", () => {
  const writeText = vi.fn(() => Promise.resolve());
  beforeEach(() => {
    rotated.mockReset();
    writeText.mockClear();
    Object.assign(navigator, { clipboard: { writeText } });
  });
  afterEach(cleanup);

  it("после перевыпуска показывает новый ключ и остаётся на вкладке «Встроить»", () => {
    render(<Harness />);
    fireEvent.change(screen.getAllByRole("textbox")[0], {
      target: { value: "Несохранённое имя" },
    });
    fireEvent.click(screen.getByText("Встроить"));
    expect(screen.getAllByText(/old-key/).length).toBeGreaterThan(0);

    fireEvent.click(screen.getByText("Перевыпустить ключ"));

    expect(rotated).toHaveBeenCalledWith("f1");
    expect(screen.queryByText(/old-key/)).toBeNull();
    expect(screen.getAllByText(/new-key/).length).toBeGreaterThan(0);
    expect(screen.getByText("Перевыпустить ключ")).toBeTruthy();

    fireEvent.click(screen.getByText("Настройки"));
    expect(screen.getByDisplayValue("Несохранённое имя")).toBeTruthy();
  });

  it("«Скопировать» копирует ровно тот код, что показан в поле", async () => {
    render(<Harness />);
    fireEvent.click(screen.getByText("Встроить"));
    const shown = (document.getElementById("embed-snippet-textarea") as HTMLTextAreaElement)
      .value;
    await act(async () => {
      fireEvent.click(screen.getByText("Скопировать"));
    });
    expect(writeText).toHaveBeenCalledWith(shown);
    expect(shown).toContain('<div id="drinkx-form-site"></div>');
  });
});
