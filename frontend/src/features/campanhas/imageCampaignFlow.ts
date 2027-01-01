export type ImageCampaignDispatch = {
  enviados: string[];
  ja_tentados: string[];
  falhas: { cliente_id: string; motivo: string }[];
};

export class ImageCampaignFlowError extends Error {
  readonly campaignId: string;

  constructor(campaignId: string, cause: unknown) {
    super(cause instanceof Error ? cause.message : "Falha ao processar campanha com imagem");
    this.campaignId = campaignId;
  }
}

export async function runImageCampaign(
  operations: {
    create: (data: { imagens_base64: string[]; destinatarios: string[] }) => Promise<{ id: string }>;
    simulate: (id: string) => Promise<{ destinatarios_simulados: number; destinatarios_ignorados?: number }>;
    send: (id: string) => Promise<ImageCampaignDispatch>;
  },
  images: string[],
  recipients: string[],
): Promise<{ campaignId: string; dispatch: ImageCampaignDispatch }> {
  const campaign = await operations.create({ imagens_base64: images, destinatarios: recipients });
  try {
    const simulation = await operations.simulate(campaign.id);
    if (simulation.destinatarios_simulados !== recipients.length || simulation.destinatarios_ignorados) {
      throw new Error("A simulação não confirmou todos os destinatários. Revise o rascunho no histórico antes de enviar.");
    }
    return { campaignId: campaign.id, dispatch: await operations.send(campaign.id) };
  } catch (error) {
    throw new ImageCampaignFlowError(campaign.id, error);
  }
}
