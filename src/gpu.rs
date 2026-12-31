//! Logica do corte, separada do UEFI para poder ser testada no Windows.

/// Indices de registrador (em palavras de 32 bits), iguais aos usados no Linux.
pub const CC: usize = 0x1260 + 0x100F;
pub const USER: usize = 0x1260 + 0x1010;
pub const GRBM_GFX_INDEX: usize = 0xA000 + 0x2200;
const TODOS: u32 = 0xE000_0000;

const CC_LIVRE: u32 = 0xFFF0_0001;
const WGP3_CORTADO: u32 = 0x0008_0000;

/// (SE, SA, USER de fabrica) vistos nesta placa.
const FABRICA: [(u32, u32, u32); 4] =
    [(0, 0, 0), (0, 1, WGP3_CORTADO), (1, 0, 0), (1, 1, WGP3_CORTADO)];

pub trait Regs {
    fn ler(&self, reg: usize) -> u32;
    fn escrever(&self, reg: usize, valor: u32);
}

#[derive(Debug, PartialEq)]
pub enum Erro {
    /// A placa nao esta como na leitura feita no Linux; nada foi alterado.
    Diferente { se: u32, sa: u32, cc: u32, user: u32 },
    /// A placa ignorou a escrita.
    Bloqueado { se: u32, sa: u32, user: u32 },
}

fn escolher(r: &impl Regs, se: u32, sa: u32) {
    r.escrever(GRBM_GFX_INDEX, (1 << 30) | (se << 16) | (sa << 8));
}

fn conferir(r: &impl Regs, aceita: impl Fn(u32, u32) -> bool) -> Result<(), Erro> {
    for (se, sa, fabrica) in FABRICA {
        escolher(r, se, sa);
        let (cc, user) = (r.ler(CC), r.ler(USER));
        if cc != CC_LIVRE || !aceita(user, fabrica) {
            return Err(Erro::Diferente { se, sa, cc, user });
        }
    }
    Ok(())
}

fn gravar(r: &impl Regs, valor: impl Fn(u32) -> u32) -> Result<(), Erro> {
    for (se, sa, fabrica) in FABRICA {
        if fabrica != 0 {
            escolher(r, se, sa);
            r.escrever(USER, valor(fabrica));
            let user = r.ler(USER);
            if user != valor(fabrica) {
                return Err(Erro::Bloqueado { se, sa, user });
            }
        }
    }
    Ok(())
}

/// Limpa o corte. Se a placa estiver diferente do esperado, nao altera USER.
/// O corte ja limpo (reinicio sem reset da placa) tambem vale.
pub fn limpar(r: &impl Regs) -> Result<(), Erro> {
    let res = conferir(r, |user, fabrica| user == fabrica || user == 0).and_then(|_| gravar(r, |_| 0));
    r.escrever(GRBM_GFX_INDEX, TODOS);
    if let Err(Erro::Bloqueado { .. }) = res {
        restaurar(r);
    }
    res
}

/// Confere se os 32 CUs continuam liberados.
pub fn liberado(r: &impl Regs) -> bool {
    let res = conferir(r, |user, _| user == 0);
    r.escrever(GRBM_GFX_INDEX, TODOS);
    res.is_ok()
}

/// Devolve o corte de fabrica.
pub fn restaurar(r: &impl Regs) -> bool {
    let res = gravar(r, |f| f);
    r.escrever(GRBM_GFX_INDEX, TODOS);
    res.is_ok()
}

#[cfg(test)]
mod testes {
    use super::*;
    use std::cell::{Cell, RefCell};
    use std::collections::HashMap;

    struct Placa {
        indice: Cell<u32>,
        cc: Cell<u32>,
        user: RefCell<HashMap<(u32, u32), u32>>,
        escritas_user: Cell<u32>,
        travada: bool,
    }

    fn placa(travada: bool) -> Placa {
        Placa {
            indice: Cell::new(TODOS),
            cc: Cell::new(CC_LIVRE),
            user: RefCell::new(FABRICA.iter().map(|&(a, b, u)| ((a, b), u)).collect()),
            escritas_user: Cell::new(0),
            travada,
        }
    }

    impl Placa {
        fn banco(&self) -> (u32, u32) {
            let i = self.indice.get();
            assert_eq!(i >> 29, 0b010, "acesso sem escolher SE/SA");
            ((i >> 16) & 0xFF, (i >> 8) & 0xFF)
        }
    }

    impl Regs for Placa {
        fn ler(&self, reg: usize) -> u32 {
            match reg {
                CC => self.cc.get(),
                USER => self.user.borrow()[&self.banco()],
                _ => panic!("leitura inesperada 0x{reg:x}"),
            }
        }
        fn escrever(&self, reg: usize, v: u32) {
            match reg {
                GRBM_GFX_INDEX => self.indice.set(v),
                USER => {
                    self.escritas_user.set(self.escritas_user.get() + 1);
                    if !self.travada {
                        self.user.borrow_mut().insert(self.banco(), v);
                    }
                }
                _ => panic!("escrita inesperada 0x{reg:x}"),
            }
        }
    }

    #[test]
    fn enderecos_iguais_aos_do_linux() {
        assert_eq!((CC, USER, GRBM_GFX_INDEX), (0x226F, 0x2270, 0xC200));
    }

    #[test]
    fn limpa_e_restaura() {
        let p = placa(false);
        assert_eq!(limpar(&p), Ok(()));
        assert!(liberado(&p));
        assert!(p.user.borrow().values().all(|&u| u == 0));
        assert_eq!((p.indice.get(), p.escritas_user.get()), (TODOS, 2));
        assert!(restaurar(&p));
        assert!(!liberado(&p));
        assert_eq!(p.user.borrow()[&(1, 1)], WGP3_CORTADO);
        assert_eq!(p.user.borrow()[&(0, 0)], 0);
    }

    #[test]
    fn corte_ja_limpo_e_aceito() {
        for limpos in [vec![(0, 1), (1, 1)], vec![(1, 1)]] {
            let p = placa(false);
            for k in limpos {
                p.user.borrow_mut().insert(k, 0);
            }
            assert_eq!(limpar(&p), Ok(()));
            assert!(liberado(&p));
        }
    }

    #[test]
    fn placa_diferente_nao_e_alterada() {
        for (cc, user) in [(0xFFF8_0001, WGP3_CORTADO), (CC_LIVRE, 0x0004_0000), (!0, !0)] {
            let p = placa(false);
            p.cc.set(cc);
            p.user.borrow_mut().insert((1, 1), user);
            assert!(matches!(limpar(&p), Err(Erro::Diferente { .. })));
            assert_eq!((p.escritas_user.get(), p.indice.get()), (0, TODOS));
        }
    }

    #[test]
    fn escrita_bloqueada_e_percebida() {
        let p = placa(true);
        assert!(matches!(limpar(&p), Err(Erro::Bloqueado { se: 0, sa: 1, .. })));
        assert_eq!(p.indice.get(), TODOS);
    }
}
