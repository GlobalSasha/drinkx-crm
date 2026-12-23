import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { DriveFolder, LeadDrive, LeadOut } from "@/lib/types";

const api = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), delete: vi.fn(), postFormData: vi.fn() }));
vi.mock("@/lib/api-client", async (original) => ({
  ...(await original<typeof import("@/lib/api-client")>()),
  api,
}));

import { ApiError } from "@/lib/api-client";
import { DocumentsCard } from "./DocumentsCard";
import { DocumentsTab } from "./DocumentsTab";

const folder: DriveFolder = {
  id: "lenta", name: "Лента", path: ["Партнеры", "Лента"], url: "https://drive.google.com/lenta",
  files_total: 2, modified_at: null, linked_leads: 0,
};
const file = {
  id: "f1", name: "Договор Лента.docx", kind: "word", size: 1024, modified_at: "2026-12-20T10:00:00Z",
  modified_by: "Кирилл", url: "https://drive.google.com/f1", path: [],
};
const state = (over: Partial<LeadDrive> = {}): LeadDrive => ({
  enabled: true, ready: true, stale: false, synced_at: null, folder: null, missing: false,
  shared_leads: 0, latest: null, groups: [], suggestions: [], ...over,
});
const lead = { id: "l1", company_name: "Лента" } as LeadOut;

let drive: LeadDrive;
let listing: (url: string) => unknown;

function show(ui: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

beforeEach(() => {
  listing = () => ({
    breadcrumbs: [{ id: "lenta", name: "Лента" }], url: folder.url, total: 1, files: [file],
    folders: [{ ...folder, id: "sub", name: "Архив", path: [], files_total: 1 }],
  });
  api.get.mockImplementation(async (url: string) =>
    url === "/leads/l1/drive" ? drive : listing(url),
  );
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("DocumentsTab", () => {
  it("предлагает папку, предупреждает об общей и привязывает по кнопке", async () => {
    drive = state({ suggestions: [{ ...folder, linked_leads: 1 }] });
    api.put.mockResolvedValue(state({ folder, groups: ["documents"] }));
    show(<DocumentsTab lead={lead} />);
    expect(await screen.findByText("Нашли папку «Лента»")).toBeInTheDocument();
    expect(screen.getByText("Эта же папка у ещё одного лида")).toBeInTheDocument();
    expect(api.put).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Привязать папку" }));
    expect(api.put).toHaveBeenCalledWith("/leads/l1/drive", { folder_id: "lenta" });
    expect(await screen.findByText("Договор Лента.docx")).toBeInTheDocument();
  });

  it("файл открывается на Диске в новой вкладке, подпапка — здесь же", async () => {
    drive = state({ folder, groups: ["documents"] });
    show(<DocumentsTab lead={lead} />);
    const row = await screen.findByRole("link", { name: /Договор Лента\.docx/ });
    expect(row).toHaveAttribute("href", "https://drive.google.com/f1");
    expect(row).toHaveAttribute("target", "_blank");
    await userEvent.click(screen.getByRole("button", { name: /Архив/ }));
    await waitFor(() =>
      expect(api.get).toHaveBeenCalledWith("/leads/l1/drive/items?folder=sub", expect.anything()),
    );
  });

  it("поиск без результата можно сбросить", async () => {
    drive = state({ folder, groups: ["documents"] });
    const full = listing;
    listing = (url) =>
      url.includes("q=") ? { breadcrumbs: [], url: "", total: 0, files: [], folders: [] } : full(url);
    show(<DocumentsTab lead={lead} />);
    await screen.findByText("Договор Лента.docx");
    await userEvent.type(screen.getByLabelText("Поиск по названию"), "нет такого");
    await userEvent.click(await screen.findByRole("button", { name: "Сбросить фильтры" }));
    expect(await screen.findByText("Договор Лента.docx")).toBeInTheDocument();
    expect(screen.getByLabelText("Поиск по названию")).toHaveValue("");
  });

  it("отвязка переспрашивает и обещает не трогать Диск", async () => {
    drive = state({ folder });
    api.delete.mockResolvedValue(state());
    show(<DocumentsTab lead={lead} />);
    await userEvent.click(await screen.findByRole("button", { name: "Действия с папкой" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Отвязать папку" }));
    expect(api.delete).not.toHaveBeenCalled();
    expect(screen.getByText(/На Google Диске ничего не изменится/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Отвязать" }));
    expect(await screen.findByText("Папка не привязана")).toBeInTheDocument();
  });

  it("участник лида смотрит файлы, но не меняет папку", async () => {
    drive = state({ folder });
    show(<DocumentsTab lead={lead} readOnly />);
    await screen.findByText("Договор Лента.docx");
    expect(screen.queryByRole("button", { name: "Действия с папкой" })).toBeNull();
  });

  it("загружает в открытую подпапку; сбой — у своего файла, с повтором", async () => {
    drive = state({ folder });
    listing = (url) => ({
      breadcrumbs: [{ id: "lenta", name: "Лента" }, ...(url.includes("sub") ? [{ id: "sub", name: "Архив" }] : [])],
      url: folder.url, total: 1, files: [file],
      folders: url.includes("sub") ? [] : [{ ...folder, id: "sub", name: "Архив", path: [], files_total: 1 }],
    });
    // Участник лида папку не меняет, но файлы загружает.
    show(<DocumentsTab lead={lead} readOnly />);
    await userEvent.click(await screen.findByRole("button", { name: /Архив/ }));
    await screen.findByRole("navigation", { name: "Путь к папке" });

    api.postFormData.mockResolvedValueOnce({}).mockRejectedValueOnce(new ApiError(502, { detail: "x" }));
    const big = new File(["x"], "видео.pdf");
    Object.defineProperty(big, "size", { value: 26 * 1024 * 1024 });
    await userEvent.upload(screen.getByLabelText("Файлы для загрузки"), [
      new File(["1"], "акт.pdf"), new File(["2"], "счёт.pdf"), big,
    ]);

    expect(await screen.findByText("Не удалось загрузить")).toBeInTheDocument();
    expect(screen.getByText(/Файл больше 25 МБ/)).toBeInTheDocument();
    expect(screen.queryByText("акт.pdf")).toBeNull();
    expect(api.postFormData).toHaveBeenCalledTimes(2);
    const [url, form] = api.postFormData.mock.calls[0] as [string, FormData];
    expect([url, form.get("folder")]).toEqual(["/leads/l1/drive/files", "sub"]);

    api.postFormData.mockResolvedValueOnce({});
    await userEvent.click(screen.getByRole("button", { name: "Повторить" }));
    await waitFor(() => expect(screen.queryByText("счёт.pdf")).toBeNull());
    await userEvent.click(screen.getByRole("button", { name: "Убрать из списка: видео.pdf" }));
    expect(screen.queryByText("видео.pdf")).toBeNull();
  });

  it("файлы можно перетащить мышью", async () => {
    drive = state({ folder });
    api.postFormData.mockResolvedValue({});
    show(<DocumentsTab lead={lead} />);
    const row = await screen.findByText("Договор Лента.docx");
    fireEvent.drop(row, { dataTransfer: { types: ["Files"], files: [new File(["1"], "акт.pdf")] } });
    await waitFor(() => expect(api.postFormData).toHaveBeenCalledTimes(1));
    expect((api.postFormData.mock.calls[0][1] as FormData).get("folder")).toBeNull();
  });

  it("пропавшая папка — понятное сообщение", async () => {
    drive = state({ missing: true });
    show(<DocumentsTab lead={lead} />);
    expect(await screen.findByText("Папка на Диске не найдена")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Выбрать другую" })).toBeInTheDocument();
  });
});

describe("DocumentsCard", () => {
  it("скрыт, пока Диск не подключён", async () => {
    drive = state({ enabled: false });
    const { container } = show(<DocumentsCard leadId="l1" />);
    await waitFor(() => expect(api.get).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });
});
