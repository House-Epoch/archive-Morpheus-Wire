// ============================================================================
// Site Configuration
// ============================================================================

export interface SiteConfig {
  title: string;
  description: string;
  language: string;
}

export const siteConfig: SiteConfig = {
  title: "Morpheus Wire",
  description: "Dream, prompt, and see your idea become moving images with the first natural-language video building engine.",
  language: "en",
};

// ============================================================================
// Navigation Configuration
// ============================================================================

export interface NavItem {
  label: string;
  href: string;
}

export interface NavigationConfig {
  logo: string;
  items: NavItem[];
}

export const navigationConfig: NavigationConfig = {
  logo: "Morpheus Wire",
  items: [
    { label: "Dream", href: "#hero" },
    { label: "Prompt", href: "#services" },
    { label: "See", href: "#works" },
  ],
};

// ============================================================================
// Hero Section Configuration
// ============================================================================

export interface HeroConfig {
  title: string;
  subtitle: string;
  backgroundImage: string;
  servicesLabel: string;
  copyright: string;
}

export const heroConfig: HeroConfig = {
  title: "Morpheus Wire",
  subtitle: "Dream. Prompt. See.",
  backgroundImage: "/hero-lighthouse.jpg",
  servicesLabel: "Natural language video building",
  copyright: "Prompt to film. Script to visuals.",
};

// ============================================================================
// About Section Configuration
// ============================================================================

export interface AboutConfig {
  titleLine1: string;
  titleLine2: string;
  description: string;
  image1: string;
  image1Alt: string;
  image2: string;
  image2Alt: string;
  authorImage: string;
  authorName: string;
  authorBio: string;
}

export const aboutConfig: AboutConfig = {
  titleLine1: "The first natural-language",
  titleLine2: "video building engine",
  description: "Morpheus Wire turns an idea, script, treatment, or reference image pack into a living production workspace: story logic, cast, locations, storyboard frames, timeline clips, and final delivery.",
  image1: "/storyboard-01.jpg",
  image1Alt: "Storyboard frame generated from a natural language prompt",
  image2: "/timeline-01.jpg",
  image2Alt: "Timeline preview for prompt-to-film creation",
  authorImage: "/morpheus_single_line_loop_clean.svg",
  authorName: "Morpheus Wire",
  authorBio: "Dream, prompt, and see the cut take shape.",
};

// ============================================================================
// Works Section Configuration
// ============================================================================

export interface WorkItem {
  id: number;
  title: string;
  category: string;
  image: string;
}

export interface WorksConfig {
  title: string;
  subtitle: string;
  projects: WorkItem[];
}

export const worksConfig: WorksConfig = {
  title: "From idea to moving image",
  subtitle: "Use your own references, share the concept, then watch Morpheus Wire build the visual path from script to frames.",
  projects: [
    { id: 1, title: "Prompt to Film", category: "Natural language build", image: "/storyboard-02.jpg" },
    { id: 2, title: "Script to Visuals", category: "Scene and storyboard generation", image: "/storyboard-04.jpg" },
    { id: 3, title: "Reference-Guided Worlds", category: "Cast, locations, and props", image: "/timeline-02.jpg" },
  ],
};

// ============================================================================
// Services Section Configuration
// ============================================================================

export interface ServiceItem {
  id: string;
  title: string;
  description: string;
  image: string;
}

export interface ServicesConfig {
  title: string;
  subtitle: string;
  services: ServiceItem[];
}

export const servicesConfig: ServicesConfig = {
  title: "Dream. Prompt. See.",
  subtitle: "A single web-deployed creation engine for turning language and references into cinematic structure, images, clips, and exports.",
  services: [
    {
      id: "dream",
      title: "Dream",
      description: "Start with a sentence, a treatment, a screenplay, or a messy bundle of notes. Morpheus Wire translates the idea into production-ready story structure.",
      image: "/hero-lighthouse.jpg",
    },
    {
      id: "prompt",
      title: "Prompt",
      description: "Direct with natural language. Ask for a new tone, upload reference images, revise a frame, or guide cast, props, and locations without leaving the workspace.",
      image: "/storyboard-03.jpg",
    },
    {
      id: "see",
      title: "See",
      description: "Review visual references, storyboard images, generated timeline frames, clip previews, and the assembled film as the system builds.",
      image: "/timeline-03.jpg",
    },
  ],
};

// ============================================================================
// Testimonials Section Configuration
// ============================================================================

export interface TestimonialItem {
  id: number;
  name: string;
  title: string;
  quote: string;
  image: string;
}

export interface TestimonialsConfig {
  title: string;
  testimonials: TestimonialItem[];
}

export const testimonialsConfig: TestimonialsConfig = {
  title: "Built for creators who think in scenes",
  testimonials: [
    {
      id: 1,
      name: "Independent filmmaker",
      title: "Prompt-to-film workflow",
      quote: "Morpheus Wire feels like turning a treatment into a visual room instead of another text document.",
      image: "/storyboard-05.jpg",
    },
  ],
};

// ============================================================================
// Pricing Section Configuration
// ============================================================================

export interface PricingPlan {
  id: number;
  name: string;
  price: number;
  unit: string;
  featured: boolean;
  features: string[];
}

export interface PricingConfig {
  title: string;
  subtitle: string;
  ctaButtonText: string;
  plans: PricingPlan[];
}

export const pricingConfig: PricingConfig = {
  title: "Private rollout",
  subtitle: "Morpheus Wire is invite-only while the web deployment path is hardened for production teams.",
  ctaButtonText: "Request access",
  plans: [
    {
      id: 1,
      name: "Creator Preview",
      price: 0,
      unit: "invite",
      featured: true,
      features: ["Natural language project intake", "Reference image upload", "Storyboard and timeline review", "Prompt-to-film generation path"],
    },
  ],
};

// ============================================================================
// FAQ Section Configuration
// ============================================================================

export interface FAQItem {
  question: string;
  answer: string;
}

export interface FAQConfig {
  title: string;
  faqs: FAQItem[];
}

export const faqConfig: FAQConfig = {
  title: "Morpheus Wire questions",
  faqs: [
    {
      question: "What is Morpheus Wire?",
      answer: "Morpheus Wire is a natural-language video building engine: describe an idea, upload references, and move through script, storyboard, frame, clip, and export review.",
    },
    {
      question: "Can I use my own images?",
      answer: "Yes. Reference images can guide cast, locations, props, and visual direction so the generated work follows your world instead of a generic prompt.",
    },
    {
      question: "What does Prompt to Film mean?",
      answer: "It means the workspace is built around language-first direction. You prompt the idea, the revision, or the visual change, and Morpheus Wire routes it into the production pipeline.",
    },
  ],
};

// ============================================================================
// Blog Section Configuration
// ============================================================================

export interface BlogPost {
  id: number;
  title: string;
  excerpt: string;
  readTime: string;
  date: string;
  image: string;
  category: string;
}

export interface BlogConfig {
  title: string;
  subtitle: string;
  allPostsLabel: string;
  readMoreLabel: string;
  readTimePrefix: string;
  posts: BlogPost[];
}

export const blogConfig: BlogConfig = {
  title: "Build notes from the wire",
  subtitle: "Product notes on natural-language production, reference-guided generation, and prompt-to-film workflows.",
  allPostsLabel: "All notes",
  readMoreLabel: "Read note",
  readTimePrefix: "read",
  posts: [
    {
      id: 1,
      title: "From Script to Visuals",
      excerpt: "How Morpheus Wire turns story material into a visual review path before final render.",
      readTime: "3 min",
      date: "2026",
      image: "/storyboard-06.jpg",
      category: "Workflow",
    },
  ],
};

// ============================================================================
// Contact Section Configuration
// ============================================================================

export interface ContactFormOption {
  value: string;
  label: string;
}

export interface ContactConfig {
  title: string;
  subtitle: string;
  nameLabel: string;
  emailLabel: string;
  projectTypeLabel: string;
  projectTypePlaceholder: string;
  projectTypeOptions: ContactFormOption[];
  messageLabel: string;
  submitButtonText: string;
  image: string;
}

export const contactConfig: ContactConfig = {
  title: "Bring an idea to the wire",
  subtitle: "Share the story, reference style, or production path you want to test with Morpheus Wire.",
  nameLabel: "Name",
  emailLabel: "Email",
  projectTypeLabel: "Project type",
  projectTypePlaceholder: "Choose a build path",
  projectTypeOptions: [
    { value: "prompt-to-film", label: "Prompt to film" },
    { value: "script-to-visuals", label: "Script to visuals" },
    { value: "reference-guided", label: "Reference-guided world" },
  ],
  messageLabel: "What do you want to make?",
  submitButtonText: "Request access",
  image: "/closing-bg.jpg",
};

// ============================================================================
// Footer Configuration
// ============================================================================

export interface FooterLink {
  label: string;
  href: string;
  icon?: string;
}

export interface FooterConfig {
  marqueeText: string;
  marqueeHighlightChars: string[];
  navLinks1: FooterLink[];
  navLinks2: FooterLink[];
  ctaText: string;
  ctaHref: string;
  copyright: string;
  tagline: string;
}

export const footerConfig: FooterConfig = {
  marqueeText: "Dream Prompt See",
  marqueeHighlightChars: ["D", "P", "S"],
  navLinks1: [
    { label: "Dream", href: "#hero" },
    { label: "Prompt", href: "#services" },
    { label: "See", href: "#works" },
  ],
  navLinks2: [
    { label: "Access", href: "#contact" },
    { label: "FAQ", href: "#faq" },
  ],
  ctaText: "Start a film build",
  ctaHref: "#contact",
  copyright: "© Morpheus Wire",
  tagline: "The natural-language video building engine.",
};
