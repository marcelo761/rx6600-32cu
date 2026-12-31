//! The register logic, kept apart from UEFI so it can be tested on a normal OS.

/// Register indices (in 32-bit words), the same ones used on Linux.
pub const CC: usize = 0x1260 + 0x100F;
pub const USER: usize = 0x1260 + 0x1010;
pub const GRBM_GFX_INDEX: usize = 0xA000 + 0x2200;
const BROADCAST: u32 = 0xE000_0000;

const CC_ALL_AVAILABLE: u32 = 0xFFF0_0001;
const WGP3_OFF: u32 = 0x0008_0000;

/// (SE, SA, stock USER value) read on this card.
const STOCK: [(u32, u32, u32); 4] = [(0, 0, 0), (0, 1, WGP3_OFF), (1, 0, 0), (1, 1, WGP3_OFF)];

pub trait Regs {
    fn read(&self, reg: usize) -> u32;
    fn write(&self, reg: usize, value: u32);
}

#[derive(Debug, PartialEq)]
pub enum Error {
    /// The card does not match what was read on Linux; nothing was changed.
    Unexpected { se: u32, sa: u32, cc: u32, user: u32 },
    /// The card ignored the write.
    Blocked { se: u32, sa: u32, user: u32 },
}

fn select(r: &impl Regs, se: u32, sa: u32) {
    r.write(GRBM_GFX_INDEX, (1 << 30) | (se << 16) | (sa << 8));
}

fn check(r: &impl Regs, accept: impl Fn(u32, u32) -> bool) -> Result<(), Error> {
    for (se, sa, stock) in STOCK {
        select(r, se, sa);
        let (cc, user) = (r.read(CC), r.read(USER));
        if cc != CC_ALL_AVAILABLE || !accept(user, stock) {
            return Err(Error::Unexpected { se, sa, cc, user });
        }
    }
    Ok(())
}

fn write_user(r: &impl Regs, value: impl Fn(u32) -> u32) -> Result<(), Error> {
    for (se, sa, stock) in STOCK {
        if stock != 0 {
            select(r, se, sa);
            r.write(USER, value(stock));
            let user = r.read(USER);
            if user != value(stock) {
                return Err(Error::Blocked { se, sa, user });
            }
        }
    }
    Ok(())
}

/// Clears the cut. If the card is not in the expected state, USER is not changed.
/// An already cleared cut (reboot without a GPU reset) is accepted too.
pub fn unlock(r: &impl Regs) -> Result<(), Error> {
    let res = check(r, |user, stock| user == stock || user == 0).and_then(|_| write_user(r, |_| 0));
    r.write(GRBM_GFX_INDEX, BROADCAST);
    if let Err(Error::Blocked { .. }) = res {
        restore(r);
    }
    res
}

/// Checks that the 32 CUs are still enabled.
pub fn unlocked(r: &impl Regs) -> bool {
    let res = check(r, |user, _| user == 0);
    r.write(GRBM_GFX_INDEX, BROADCAST);
    res.is_ok()
}

/// Puts the stock cut back.
pub fn restore(r: &impl Regs) -> bool {
    let res = write_user(r, |stock| stock);
    r.write(GRBM_GFX_INDEX, BROADCAST);
    res.is_ok()
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::{Cell, RefCell};
    use std::collections::HashMap;

    struct Card {
        index: Cell<u32>,
        cc: Cell<u32>,
        user: RefCell<HashMap<(u32, u32), u32>>,
        user_writes: Cell<u32>,
        locked: bool,
    }

    fn card(locked: bool) -> Card {
        Card {
            index: Cell::new(BROADCAST),
            cc: Cell::new(CC_ALL_AVAILABLE),
            user: RefCell::new(STOCK.iter().map(|&(a, b, u)| ((a, b), u)).collect()),
            user_writes: Cell::new(0),
            locked,
        }
    }

    impl Card {
        fn bank(&self) -> (u32, u32) {
            let i = self.index.get();
            assert_eq!(i >> 29, 0b010, "access without selecting SE/SA");
            ((i >> 16) & 0xFF, (i >> 8) & 0xFF)
        }
    }

    impl Regs for Card {
        fn read(&self, reg: usize) -> u32 {
            match reg {
                CC => self.cc.get(),
                USER => self.user.borrow()[&self.bank()],
                _ => panic!("unexpected read 0x{reg:x}"),
            }
        }
        fn write(&self, reg: usize, v: u32) {
            match reg {
                GRBM_GFX_INDEX => self.index.set(v),
                USER => {
                    self.user_writes.set(self.user_writes.get() + 1);
                    if !self.locked {
                        self.user.borrow_mut().insert(self.bank(), v);
                    }
                }
                _ => panic!("unexpected write 0x{reg:x}"),
            }
        }
    }

    #[test]
    fn addresses_match_linux() {
        assert_eq!((CC, USER, GRBM_GFX_INDEX), (0x226F, 0x2270, 0xC200));
    }

    #[test]
    fn unlocks_and_restores() {
        let c = card(false);
        assert_eq!(unlock(&c), Ok(()));
        assert!(unlocked(&c));
        assert!(c.user.borrow().values().all(|&u| u == 0));
        assert_eq!((c.index.get(), c.user_writes.get()), (BROADCAST, 2));
        assert!(restore(&c));
        assert!(!unlocked(&c));
        assert_eq!(c.user.borrow()[&(1, 1)], WGP3_OFF);
        assert_eq!(c.user.borrow()[&(0, 0)], 0);
    }

    #[test]
    fn already_unlocked_is_accepted() {
        for cleared in [vec![(0, 1), (1, 1)], vec![(1, 1)]] {
            let c = card(false);
            for k in cleared {
                c.user.borrow_mut().insert(k, 0);
            }
            assert_eq!(unlock(&c), Ok(()));
            assert!(unlocked(&c));
        }
    }

    #[test]
    fn unexpected_card_is_not_changed() {
        for (cc, user) in [(0xFFF8_0001, WGP3_OFF), (CC_ALL_AVAILABLE, 0x0004_0000), (!0, !0)] {
            let c = card(false);
            c.cc.set(cc);
            c.user.borrow_mut().insert((1, 1), user);
            assert!(matches!(unlock(&c), Err(Error::Unexpected { .. })));
            assert_eq!((c.user_writes.get(), c.index.get()), (0, BROADCAST));
        }
    }

    #[test]
    fn blocked_write_is_noticed() {
        let c = card(true);
        assert!(matches!(unlock(&c), Err(Error::Blocked { se: 0, sa: 1, .. })));
        assert_eq!(c.index.get(), BROADCAST);
    }
}
